# SPDX-License-Identifier: GPL-3.0-or-later
"""Procedural enclosure, inward shell and lining fixtures for Blender."""

import json
from math import cos, sin, tau
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_scripts"))
from enclosed_interior_cull import apply_interior_mask, make_interior_mask


def box(center, half, *, invert=False, open_side=False):
    x, y, z = center
    a, b, c = half
    vertices = [(x-a, y-b, z-c), (x+a, y-b, z-c), (x+a, y+b, z-c), (x-a, y+b, z-c),
                (x-a, y-b, z+c), (x+a, y-b, z+c), (x+a, y+b, z+c), (x-a, y+b, z+c)]
    faces = [(3, 2, 1, 0), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)]
    if open_side:
        faces.pop()
    return vertices, [tuple(reversed(face)) for face in faces] if invert else faces


def joined(name, parts):
    vertices, faces, slots = [], [], []
    for index, (_, (points, polygons)) in enumerate(parts):
        offset = len(vertices)
        vertices.extend(points)
        faces.extend(tuple(offset + vertex for vertex in face) for face in polygons)
        slots.extend([index] * len(polygons))
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    for index, (role, _) in enumerate(parts):
        material = bpy.data.materials.new(role)
        material.diffuse_color = (0.20 + (index % 3) * 0.20, 0.28 + (index % 2) * 0.10, 0.46, 1)
        data.materials.append(material)
    layer = data.uv_layers.new(name="Primary")
    for polygon, slot in zip(data.polygons, slots):
        polygon.material_index = slot
        polygon.use_smooth = polygon.index % 2 == 0
        for index, loop in enumerate(polygon.loop_indices):
            layer.uv[loop].vector = (0.05 + index * 0.19, 0.10 + (polygon.index % 5) * 0.13)
    return obj


def fixtures(root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    left, right = (-1.12, 0, 0), (1.12, 0, 0)
    fragment = [(1.12 + x, y, z) for x, y, z in
                ((-.27, -.27, -.24), (.27, -.27, .24), (-.27, .27, .24), (.27, .27, -.24))]
    joined("Garment", [
        ("OuterA", box(left, (1, 1, 1))),
        ("InnerShell", box(left, (.91, .91, .91), invert=True)),
        ("OuterB", box(right, (1, 1, 1))),
        ("BlindFragment", (fragment, [(0, 1, 2), (0, 3, 1), (0, 2, 3)])),
        ("Lining", ([(.8, -.32, .56), (1.42, -.32, .56), (1.42, .32, .56), (.8, .32, .56)], [(0, 1, 2, 3)])),
        ("ExteriorAccessory", box((2.36, 0, 0), (.11, .16, .19))),
    ])
    joined("SeparateSceneMesh", [("Separate", box((-1.12, 0, 0), (.10, .10, .10)))])
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "enclosed.blend"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    joined("ThinGarment", [
        ("Cloth", box((0, 0, 0), (1, .85, .045))),
        ("Lining", box((0, 0, 0), (.94, .80, .018), invert=True)),
    ])
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "thin.blend"))


def signature(obj):
    mesh = obj.data
    layer = mesh.uv_layers.active
    return sorted(
        (mesh.materials[face.material_index].name, face.use_smooth,
         tuple((tuple(mesh.vertices[mesh.loops[i].vertex_index].co), tuple(layer.uv[i].vector))
               for i in face.loop_indices))
        for face in mesh.polygons
    )


def run_contracts(root):
    fixtures(root)
    bpy.ops.wm.open_mainfile(filepath=str(root / "enclosed.blend"))
    target = bpy.data.objects["Garment"]
    separate = bpy.data.objects["SeparateSceneMesh"]
    source, other = signature(target), signature(separate)
    mask = make_interior_mask(target)
    report = mask["inspection"]
    assert report["view_count"] == 200 and report["view_probes"] == 1800, report
    assert report["protected_faces"] == 1
    assert {row["classification"]: row["faces"] for row in report["candidates"]} == {
        "opposing_inner_shell": 6, "enclosed_fragment": 3,
    }, report
    for invalid in ({**mask, "geometry_sha256": "stale"}, {**mask, "selected_faces": [mask["selected_faces"][0]]},
                    {**mask, "selected_faces": [*mask["selected_faces"], 0]}):
        try:
            apply_interior_mask(target, invalid)
        except ValueError:
            assert signature(target) == source
        else:
            raise AssertionError("Invalid mask was applied")
    result = apply_interior_mask(target, mask)
    assert result == {"pre_faces": 28, "deleted_faces": 9, "post_faces": 19, "protected_faces": 1}, result
    assert signature(target) == [row for row in source if row[0] not in {"InnerShell", "BlindFragment"}]
    assert signature(separate) == other

    bpy.ops.wm.open_mainfile(filepath=str(root / "thin.blend"))
    thin = bpy.data.objects["ThinGarment"]
    original = signature(thin)
    mask = make_interior_mask(thin)
    assert mask["inspection"]["protection"] == "thin_sheet" and mask["inspection"]["protected_faces"] == 12
    assert apply_interior_mask(thin, mask)["deleted_faces"] == 0
    assert signature(thin) == original

    bpy.ops.wm.read_factory_settings(use_empty=True)
    open_housing = joined("OpenHousing", [
        ("Open", box((0, 0, 0), (1, 1, 1), open_side=True)),
        ("VisibleInOpening", box((0, 0, 0), (.22, .22, .22))),
    ])
    assert make_interior_mask(open_housing)["selected_faces"] == []
    rows, cols = 40, 20
    vertices, faces = [], []
    for i in range(rows):
        a = i * tau / rows
        for j in range(cols):
            b = j * tau / cols
            radius = 1.0 + .38 * cos(b)
            vertices.append((radius * cos(a), radius * sin(a), .80 * sin(b)))
    for i in range(rows):
        for j in range(cols):
            a, b = i * cols, ((i + 1) % rows) * cols
            k = (j + 1) % cols
            faces.append((a+j, b+j, b+k, a+k))
    concave = joined("ConcaveHousing", [
        ("Torus", (vertices, faces)), ("VisibleInTunnel", box((0, 0, 0), (.16, .16, .16))),
    ])
    mask = make_interior_mask(concave)
    assert mask["inspection"]["view_probes"] > 0 and mask["selected_faces"] == [], mask
    (root / "contracts.json").write_text(json.dumps({"enclosed": result, "concave": mask["inspection"]}),
                                         encoding="utf-8")


def verify_exports(root):
    report = {}
    for stem, name, removed in (("enclosed", "Garment", {"InnerShell", "BlindFragment"}),
                                ("thin", "ThinGarment", set())):
        folder = root / f"{stem}-cli"
        bpy.ops.wm.open_mainfile(filepath=str(root / f"{stem}.blend"))
        before = signature(bpy.data.objects[name])
        others = {obj.name: signature(obj) for obj in bpy.context.scene.objects if obj.type == "MESH" and obj.name != name}
        expected = [row for row in before if row[0] not in removed]
        bpy.ops.wm.open_mainfile(filepath=str(folder / f"{stem}_visual_culled.blend"))
        assert signature(bpy.data.objects[name]) == expected
        assert all(signature(bpy.data.objects[other]) == retained for other, retained in others.items())
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(folder / f"{stem}_visual_culled.glb"))
        data = bpy.data.objects[name].data
        roles = {data.materials[face.material_index].name for face in data.polygons}
        assert roles == {item[0] for item in expected} and data.uv_layers.active
        expected_tris = sum(len(item[2]) - 2 for item in expected)
        assert len(data.polygons) == expected_tris
        report[stem] = {"faces_before": len(before), "removed": len(before) - len(expected),
                        "kept_blend_faces_identical": len(expected), "glb_triangles": len(data.polygons),
                        "glb_materials": sorted(roles)}
    (root / "export_verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    mode, root = sys.argv[sys.argv.index("--") + 1:]
    globals()[mode](Path(root))
