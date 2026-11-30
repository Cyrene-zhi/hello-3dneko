"""Shared camera ray batching for the two face-ID pickers."""

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def build_face_bvh(obj, *, with_bounds=False):
    """Build the picker BVH in polygon order from the evaluated mesh."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        matrix = obj.matrix_world
        vertices = [matrix @ vertex.co for vertex in mesh.vertices]
        polygons = [tuple(polygon.vertices) for polygon in mesh.polygons]
        tree = BVHTree.FromPolygons(vertices, polygons)
        if not with_bounds:
            return tree
        if not vertices:
            return tree, None
        coords = np.empty(len(vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", coords)
        local_min = coords.reshape(-1, 3).min(axis=0)
        local_max = coords.reshape(-1, 3).max(axis=0)
        corners = np.array([
            matrix @ Vector((x, y, z))
            for x in (local_min[0], local_max[0])
            for y in (local_min[1], local_max[1])
            for z in (local_min[2], local_max[2])
        ])
        # Bound the float32 transform error even when its terms cancel.
        magnitude = np.abs(np.array(matrix)[:3, :3]) @ np.maximum(np.abs(local_min), np.abs(local_max))
        magnitude += np.abs(np.array(matrix.translation))
        padding = 32 * np.finfo(np.float32).eps * np.maximum(1, magnitude)
        return tree, (corners.min(axis=0) - padding, corners.max(axis=0) + padding)
    finally:
        evaluated.to_mesh_clear()


def _rays_in_bounds(rays, eye, bounds):
    """Conservative ray/AABB test. Blender still intersects every retained ray."""
    if bounds is None or not np.isfinite(bounds).all():
        return np.arange(len(rays))
    margin = 32 * np.finfo(np.float32).eps * (np.abs(eye) + 50.0)
    lower = bounds[0] - margin - eye
    upper = bounds[1] + margin - eye
    enter = np.zeros(len(rays))
    leave = np.full(len(rays), np.inf)
    for axis, direction in enumerate(rays.T):
        moving = direction != 0.0
        ta = np.divide(lower[axis], direction, out=np.zeros_like(enter), where=moving)
        tb = np.divide(upper[axis], direction, out=np.zeros_like(leave), where=moving)
        np.maximum(enter, np.minimum(ta, tb), out=enter, where=moving)
        np.minimum(leave, np.maximum(ta, tb), out=leave, where=moving)
        if lower[axis] > 0.0 or upper[axis] < 0.0:
            leave[~moving] = -1.0
    return np.flatnonzero(enter <= leave)


def raycast_face_ids(frame, origin, target, occluders, resolution, *, strict_occlusion, bounds):
    """Return the nearest visible target polygon ID at each pixel center."""
    ids = np.full((resolution, resolution), -1, dtype=np.int32)
    if not resolution:
        return ids

    top_right, _, bottom_left, top_left = frame
    start = np.asarray(top_left, dtype=np.float32)
    right = np.asarray(top_right - top_left, dtype=np.float32)
    down = np.asarray(bottom_left - top_left, dtype=np.float32)
    eye = np.asarray(origin, dtype=np.float32)
    fractions = ((np.arange(resolution, dtype=np.float64) + 0.5) / resolution).astype(np.float32)
    columns = fractions[:, None] * right
    cast_target = target.ray_cast
    cast_occluders = [tree.ray_cast for tree in occluders]
    for first_row in range(0, resolution, 32):
        rows = start + fractions[first_row : first_row + 32, None] * down
        directions = rows[:, None, :] + columns[None, :, :] - eye
        directions = directions.reshape(-1, 3)
        candidates = _rays_in_bounds(directions, eye, bounds)
        rays = directions[candidates].tolist()
        tile = ids[first_row : first_row + len(rows)].reshape(-1)
        visible = [-1] * len(rays)
        for index, direction in enumerate(rays):
            # Preserve Blender's float32 rounding at shared edges and grazing hits.
            ray = Vector(direction).normalized()
            _, _, face, distance = cast_target(origin, ray, 50.0)
            if face is None:
                continue
            limit = distance - 1e-4
            for cast in cast_occluders:
                hit, _, _, hit_distance = cast(origin, ray, limit)
                if hit is not None and (not strict_occlusion or hit_distance < limit):
                    break
            else:
                visible[index] = face
        tile[candidates] = visible
    return ids
