"""Procedural quad strips and separated curved hair for Blender integration tests."""

import math
import sys
from pathlib import Path

import bmesh
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender_scripts"))
from cloth_rig_toolkit import _quad_chord_cuts, _subdivide_post_wrap_chords


def mesh_object(name, coords, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(coords, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def check_quad_strips():
    cloth = mesh_object("Cloth", [(x, y, 0) for y in (0.0, 0.1, 0.2) for x in (0.0, 0.3)],
                        [(0, 1, 3, 2), (2, 3, 5, 4)])
    skin = mesh_object("Skin", [(2.10, -0.01, -0.005), (2.20, -0.01, -0.005),
                               (2.20, 0.01, -0.005), (2.10, 0.01, -0.005)], [(0, 1, 2, 3)])
    skin.location.x = -2
    cloth.data.materials.append(bpy.data.materials.new("Test cloth"))
    cloth.data.polygons[0].use_smooth = True
    uv = cloth.data.uv_layers.new(name="Test UV").uv
    for loop in cloth.data.loops:
        uv[loop.index].vector = cloth.data.vertices[loop.vertex_index].co.xy
    before = [vertex.co[:] for vertex in cloth.data.vertices]
    bpy.context.view_layer.update()
    new = _subdivide_post_wrap_chords([skin], cloth, max_edge_len=0.12, near_skin_m=0.018, max_passes=1)
    assert new == {6, 7, 8}, new
    assert [vertex.co[:] for vertex in cloth.data.vertices[:6]] == before
    assert len(cloth.data.polygons) == 4 and all(len(poly.vertices) == 4 for poly in cloth.data.polygons)
    assert sum(poly.use_smooth for poly in cloth.data.polygons) == 2
    assert all((cloth.data.uv_layers.active.uv[loop.index].vector - cloth.data.vertices[loop.vertex_index].co.xy).length < 1e-6
               for loop in cloth.data.loops)

    bm = bmesh.new()
    face = bm.faces.new([bm.verts.new(co) for co in [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]])
    seed = face.edges[:2]
    assert len(_quad_chord_cuts(seed, 3)) == 2
    assert len(_quad_chord_cuts(seed, 5)) == 4
    bm.free()


def save_hair_fixture(dst):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    all_coords = []
    all_faces = []
    for shell, base_x in enumerate((-0.032, 0.032)):
        coords = []
        faces = []
        for ring in range(18):
            u = ring / 17
            cx = base_x + 0.01 * math.sin(math.pi * u)
            for corner in range(8):
                angle = corner * math.tau / 8
                coords.append((cx + 0.008 * math.cos(angle), 0.008 * math.sin(angle), 0.5 - 0.34 * u))
            if ring:
                for corner in range(8):
                    j = (corner + 1) % 8
                    faces.append(((ring - 1) * 8 + corner, (ring - 1) * 8 + j, ring * 8 + j, ring * 8 + corner))
        faces.extend([tuple(reversed(range(8))), tuple(range(17 * 8, 18 * 8))])
        mesh_object(f"Hair {shell}", coords, faces)
        all_faces.extend(tuple(v + len(all_coords) for v in face) for face in faces)
        all_coords.extend(coords)
    bpy.ops.wm.save_as_mainfile(filepath=dst)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # The thin connection models a dirty fused root while the two tails remain distinct.
    all_faces.append((0, 1, 145, 144))
    mesh_object("RootJoin", all_coords, all_faces)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(dst).with_name("root-join.blend")))


check_quad_strips()
save_hair_fixture(sys.argv[-1])
