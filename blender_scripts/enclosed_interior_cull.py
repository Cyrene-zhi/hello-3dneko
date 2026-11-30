# SPDX-License-Identifier: GPL-3.0-or-later
"""Find fully enclosed components without altering thin or visible surfaces."""

from contextlib import contextmanager
from hashlib import sha256
from math import cos, pi, sin, sqrt

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from topology_inspector import principal_extents, thin_sheet_score


SELECTOR = "enclosed_interior"
VIEW_COUNT = 200
THIN_LIMIT = 0.60


def _source_geometry(obj):
    mesh = obj.data
    xyz = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    loops = np.empty(len(mesh.loops), dtype=np.int32)
    counts = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.vertices.foreach_get("co", xyz.ravel())
    mesh.loops.foreach_get("vertex_index", loops)
    mesh.polygons.foreach_get("loop_total", counts)
    transform = np.asarray(obj.matrix_world, dtype=np.float64)
    fingerprint = sha256()
    for array in (xyz, loops, counts, transform):
        fingerprint.update(array.tobytes())
    return xyz @ transform[:3, :3].T + transform[:3, 3], fingerprint.hexdigest()


def _sphere_views():
    golden = pi * (3.0 - sqrt(5.0))
    for i in range(VIEW_COUNT):
        z = 1.0 - (2 * i + 1) / VIEW_COUNT
        radius = sqrt(1.0 - z * z)
        yield Vector((radius * cos(i * golden), radius * sin(i * golden), z))


def _components(bm):
    unseen = set(bm.faces)
    for seed in bm.faces:
        if seed not in unseen:
            continue
        unseen.remove(seed)
        faces = [seed]
        for face in faces:
            for edge in face.edges:
                for neighbor in edge.link_faces:
                    if neighbor in unseen:
                        unseen.remove(neighbor)
                        faces.append(neighbor)
        yield sorted(faces, key=lambda face: face.index)


def _tree(faces):
    vertices = {}
    polygons = []
    for face in faces:
        polygons.append([vertices.setdefault(vertex, len(vertices)) for vertex in face.verts])
    return BVHTree.FromPolygons([vertex.co for vertex in vertices], polygons)


def _inside(tree, point, direction, distance, epsilon):
    # Parity distinguishes interior points from an exterior concavity.
    crossings = 0
    origin = point.copy()
    remaining = distance
    while remaining > 0:
        hit, normal, _, traveled = tree.ray_cast(origin, direction, remaining)
        if hit is None:
            return bool(crossings % 2), crossings
        incidence = abs(normal.dot(direction))
        if traveled <= epsilon or incidence < 1e-5:
            return False, crossings
        crossings += 1
        step = 2.0 * epsilon / incidence
        origin = hit + direction * step
        remaining -= traveled + step
    return bool(crossings % 2), crossings


def _test_enclosure(candidate, outer, directions, counts, epsilon):
    if "tree" not in outer:
        outer["tree"] = _tree(outer["faces"])
    if "tree" not in candidate:
        candidate["tree"] = _tree(candidate["faces"])
    tree = outer["tree"]
    if tree.overlap(candidate["tree"]):
        return None
    distance = float(np.linalg.norm(outer["hi"] - outer["lo"])) * 1.01
    faces = candidate["faces"]
    stride = max(1, (len(faces) + 11) // 12)
    witnesses = [face for face in faces[::stride] if face.normal.length_squared > 0]
    if not witnesses:
        return None
    opposing = 0
    for face in witnesses:
        point = face.calc_center_median()
        for direction in directions:
            inside, crossings = _inside(tree, point, direction, distance, epsilon)
            counts["view_probes"] += 1
            counts["surface_crossings"] += crossings
            if not inside:
                return None
        normal = face.normal.normalized()
        hit, hit_normal, _, _ = tree.ray_cast(point - normal * epsilon, -normal, min(distance, 0.08 * distance))
        opposing += int(hit is not None and normal.dot(hit_normal) < -0.65)
    return opposing, len(witnesses)


def make_interior_mask(obj):
    points, digest = _source_geometry(obj)
    score = thin_sheet_score(principal_extents(points))
    report = {
        "view_count": VIEW_COUNT, "view_probes": 0, "surface_crossings": 0,
        "thin_sheet_score": score, "thin_sheet_threshold": THIN_LIMIT,
        "protected_faces": 0, "candidates": [], "eligible_face_groups": [],
    }
    mask = {"selector": SELECTOR, "target_mesh": obj.name, "geometry_sha256": digest,
            "selected_faces": [], "inspection": report}
    if score >= THIN_LIMIT or obj.modifiers or obj.data.shape_keys:
        report["protected_faces"] = len(obj.data.polygons)
        report["protection"] = "thin_sheet" if score >= THIN_LIMIT else "evaluated_geometry"
        return mask

    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.faces.index_update()
        original_id = bm.faces.layers.int.new("interior_source_id")
        for face in bm.faces:
            face[original_id] = face.index
        for vertex, xyz in zip(bm.verts, points):
            vertex.co = xyz
        extent = float(np.linalg.norm(np.ptp(points, axis=0)))
        epsilon = max(1e-8, extent * 1e-7)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=epsilon * 0.1)
        if len(bm.faces) != len(obj.data.polygons):
            report["protected_faces"] = len(obj.data.polygons)
            report["protection"] = "ambiguous_welded_face_ids"
            return mask
        bm.faces.index_update()
        bm.normal_update()
        parts = []
        for faces in _components(bm):
            coords = np.array([tuple(vertex.co) for vertex in {v for face in faces for v in face.verts}])
            lo, hi = coords.min(axis=0), coords.max(axis=0)
            closed = all(edge.is_manifold and edge.is_contiguous for face in faces for edge in face.edges)
            parts.append({"faces": faces, "lo": lo, "hi": hi, "closed": closed, "coords": coords})
        report["components"] = len(parts)
        # Largest protectors first. This uses the exterior even if it also
        # contains another removable inner shell.
        closed_shells = sorted((part for part in parts if part["closed"]),
                               key=lambda part: np.prod(part["hi"] - part["lo"]), reverse=True)
        directions = tuple(_sphere_views())
        for part in parts:
            part_score = thin_sheet_score(principal_extents(part["coords"]))
            if part_score >= THIN_LIMIT:
                report["protected_faces"] += len(part["faces"])
                continue
            for outer in closed_shells:
                if (outer is part or not np.all(part["lo"] > outer["lo"] + epsilon)
                        or not np.all(part["hi"] < outer["hi"] - epsilon)):
                    continue
                proof = _test_enclosure(part, outer, directions, report, epsilon)
                if proof is None:
                    continue
                opposing, witnesses = proof
                ids = sorted(face[original_id] for face in part["faces"])
                report["eligible_face_groups"].append(ids)
                report["candidates"].append({
                    "first_face": ids[0], "faces": len(ids), "witnesses": witnesses, "opposing_back_hits": opposing,
                    "classification": "opposing_inner_shell" if opposing / witnesses >= 0.9 else "enclosed_fragment",
                })
                mask["selected_faces"].extend(ids)
                break
    finally:
        bm.free()
    mask["selected_faces"].sort()
    return mask


def _delete_faces(mesh, selected):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[index] for index in selected], context="FACES")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()


def apply_interior_mask(obj, mask):
    if (mask.get("selector") != SELECTOR or mask.get("target_mesh") != obj.name
            or mask.get("geometry_sha256") != _source_geometry(obj)[1]):
        raise ValueError("Interior mask does not match this mesh. Preview again.")
    approved = make_interior_mask(obj)
    selected = set(mask["selected_faces"])
    eligible = [set(ids) for ids in approved["inspection"]["eligible_face_groups"]]
    if not selected.issubset(approved["selected_faces"]) or any(group & selected and not group <= selected for group in eligible):
        raise ValueError("Interior mask must select whole eligible enclosed components.")
    pre = len(obj.data.polygons)
    if selected:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        _delete_faces(obj.data, sorted(selected))
    return {"pre_faces": pre, "deleted_faces": len(selected), "post_faces": len(obj.data.polygons),
            "protected_faces": approved["inspection"]["protected_faces"]}


@contextmanager
def isolate_interior_preview(obj, selected):
    """Expose just the candidate geometry for a readable red-mask preview."""
    if not selected:
        yield obj
        return
    clone = bpy.data.objects.new("InteriorPreview", obj.data.copy())
    scene = bpy.context.scene
    scene.collection.objects.link(clone)
    clone.matrix_world = obj.matrix_world
    hidden = [(item, item.hide_render) for item in scene.objects if item.type == "MESH" and item != clone]
    try:
        for item, _ in hidden:
            item.hide_render = True
        _delete_faces(clone.data, sorted(set(range(len(obj.data.polygons))) - set(selected)))
        yield clone
    finally:
        for item, state in hidden:
            item.hide_render = state
        data = clone.data
        bpy.data.objects.remove(clone, do_unlink=True)
        if data.users == 0:
            bpy.data.meshes.remove(data)
