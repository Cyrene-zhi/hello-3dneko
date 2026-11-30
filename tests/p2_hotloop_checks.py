"""Run numerical and picker parity cases inside background Blender."""

import sys
from pathlib import Path
from unittest.mock import patch

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_scripts"))

import agent_mesh_surgeon as surgeon
import harmonic_solver as harmonic
import topology_toolkit as topo
import uv_bake_validator as uv
import visual_face_picker_culler as picker


def check_harmonic():
    rows = {1: [(0, 1.0), (2, 3.0)], 2: [(1, 1.0), (3, 1.0)], 4: [(2, 1.0)]}
    args = rows, [[1, 2], [0, 3, 5]], {0: 0.0, 3: 1.0}, [0.9, 0.2, 0.8, 0.5, 0.4, 0.0, 0.9], 2
    expected = [0.0, 0.64375, 0.64375, 1.0, 0.7625, 0.5, 0.9]
    np.testing.assert_allclose(harmonic.solve_scalar_harmonic(*args), expected, rtol=0, atol=1e-15)
    with patch.object(harmonic, "_native_kernel", return_value=None):
        np.testing.assert_allclose(harmonic.solve_scalar_harmonic(*args), expected, rtol=0, atol=1e-15)


def check_uv():
    rng = np.random.default_rng(14)
    triangles = rng.uniform(-0.1, 1.1, (128, 3, 2))
    triangles[:4] = [
        [(0, 0), (1, 0), (0, 1)],
        [(0, 1), (1, 0), (1, 1)],
        [(0, 0), (0, 1), (1, 0)],
        [(0, 0), (0.001, 0), (0, 0.00004)],
    ]
    pairs = np.column_stack((np.arange(128), rng.integers(0, 128, 128)))
    pairs[:4] = [(0, 1), (0, 2), (0, 3), (3, 0)]
    expected = np.array([uv._clip_tris_overlap_area(triangles[a].tolist(), triangles[b].tolist()) for a, b in pairs])
    np.testing.assert_array_equal(uv._clip_triangle_pairs(triangles, pairs), expected)
    with patch.object(uv, "_native_clipper", return_value=None):
        np.testing.assert_array_equal(uv._clip_triangle_pairs(triangles, pairs), expected)


def _plane(name, vertices, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def check_face_ids():
    scene = bpy.context.scene
    scene.render.resolution_x = scene.render.resolution_y = 101
    target = _plane("PickTarget", [(-0.7, -0.7, 0), (0.7, -0.7, 0), (0.7, 0.7, 0), (-0.7, 0.7, 0)],
                    [(0, 1, 2), (0, 2, 3)])
    occluder = _plane("PickBlocker", [(-0.2, -0.2, 0.10), (0.3, -0.2, 0.10), (0.3, 0.3, 0.10), (-0.2, 0.3, 0.10)],
                      [(0, 1, 2, 3)])
    cam = bpy.data.objects.new("PickCam", bpy.data.cameras.new("PickCam"))
    scene.collection.objects.link(cam)
    resolution = 101
    for location in ((0, 0, 2.5), (-0.4, 0.3, 2.3)):
        cam.location = location
        cam.rotation_euler = (-Vector(location)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()
        tr, _, bl, tl = [cam.matrix_world @ vertex for vertex in cam.data.view_frame(scene=scene)]
        origin = cam.matrix_world.translation
        target_tree = surgeon._build_bvh(target)
        blocker_tree = surgeon._build_bvh(occluder)
        expected = np.full((resolution, resolution), -1, dtype=np.int32)
        for row in range(resolution):
            start = tl + (bl - tl) * ((row + 0.5) / resolution)
            for col in range(resolution):
                direction = (start + (tr - tl) * ((col + 0.5) / resolution) - origin).normalized()
                hit, _, index, distance = target_tree.ray_cast(origin, direction, 50)
                if hit is not None and blocker_tree.ray_cast(origin, direction, distance - 1e-4)[0] is None:
                    expected[row, col] = index
        assert set(np.unique(expected)) == {-1, 0, 1}
        np.testing.assert_array_equal(surgeon._raycast_face_id(cam, target, [occluder], resolution), expected)
        np.testing.assert_array_equal(picker._raycast_face_id_buffer(cam, target, [occluder], resolution), expected)


def check_snap():
    ref = _plane("SnapReference",
                 [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0),
                  (0.005, -0.4, 0.012), (0.4, -0.4, 0.012), (0.4, 0.4, 0.012), (0.005, 0.4, 0.012)],
                 [(0, 1, 2, 3), (7, 6, 5, 4)])
    bvh, diagonal = topo._build_world_bvh(ref)
    points = [
        (-0.5, -0.04, 0.007), (-0.45, -0.04, 0.007), (-0.5, -0.01, 0.007),
        (-0.004, -0.03, 0.015), (0.001, -0.03, 0.015), (-0.003, -0.01, 0.015),
        (-0.5, 0.04, 0.4), (-0.45, 0.04, 0.4), (-0.5, 0.07, 0.4),
    ]
    for transform in (Matrix.Identity(4), Matrix.Translation((0.125, 0.25, 0.5))):
        inverse = transform.inverted()
        mesh = bmesh.new()
        try:
            vertices = [mesh.verts.new(inverse @ Vector(point)) for point in points]
            for index in range(0, len(vertices), 3):
                mesh.faces.new(vertices[index : index + 3])
            stats = topo._normal_aware_snap_bm(mesh, transform, inverse, bvh, diagonal, offset=0.002)
            assert stats == {"snapped_nearest": 3, "snapped_ray_same_side": 3, "skipped_opposite_or_far": 3}, stats
            np.testing.assert_allclose(
                [(transform @ vertex.co).z for vertex in vertices],
                [0.002] * 6 + [0.4] * 3,
                rtol=0, atol=1e-7,
            )
        finally:
            mesh.free()


check_harmonic()
check_uv()
check_face_ids()
check_snap()
