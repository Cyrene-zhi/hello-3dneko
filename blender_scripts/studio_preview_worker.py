"""Headless Blender worker for Hello 3DNeko Studio.

Runs strictly inside a child Blender process (GPL-isolated from MIT pipeline).
Supports:
  - probe: report Blender version and Cycles GPU/CPU availability.
  - render-preview: load an input .blend/.glb (or generate a procedural open-demo
    layered quad mesh), compute topology telemetry, and render front / 3/4 / back
    studio preview PNGs.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

try:
    import _cycles
except ImportError:
    _cycles = None

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from blender_runtime import configure_cycles, junk_objects
from topology_inspector import inspect_mesh_object, load_scene_file


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", choices=("probe", "render-preview"), required=True)
    parser.add_argument("--input", default="", help="Optional .blend/.glb/.gltf path; blank builds open demo mesh")
    parser.add_argument("--out", required=True, help="Output directory for JSON and PNG renders")
    parser.add_argument("--res", type=int, default=512, help="Render width/height in pixels")
    parser.add_argument("--samples", type=int, default=12, help="Cycles samples for quick preview")
    return parser.parse_args(argv)


def _add_material(name: str, color: tuple[float, float, float, float], roughness: float = 0.45):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = color
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _build_open_demo_scene() -> list[bpy.types.Object]:
    """Create a clean, 100% procedural multi-layer anime mannequin demo asset (zero private files)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    created: list[bpy.types.Object] = []

    mat_body = _add_material("Demo_Mannequin", (0.88, 0.84, 0.82, 1.0), 0.52)
    mat_dress = _add_material("Demo_InnerDress", (0.56, 0.48, 0.86, 1.0), 0.48)
    mat_corset = _add_material("Demo_WaistCorset", (0.36, 0.34, 0.78, 1.0), 0.36)
    mat_robe = _add_material("Demo_OuterRobe", (0.86, 0.88, 0.95, 1.0), 0.58)
    mat_hair = _add_material("Demo_HairStrands", (0.62, 0.58, 0.94, 1.0), 0.32)

    def _lathe(name: str, profile: list[tuple[float, float, float, float]], segs: int, mat, open_front: bool = False):
        bm = bmesh.new()
        rings = []
        for z, rx, ry, pleat in profile:
            ring = []
            for i in range(segs):
                a = (i / segs) * math.tau
                wave = 1.0 + pleat * math.sin(a * 8.0) if pleat else 1.0
                ring.append(bm.verts.new((math.sin(a) * rx * wave, -math.cos(a) * ry * wave, z)))
            rings.append(ring)
        for r in range(len(rings) - 1):
            for i in range(segs):
                ni = (i + 1) % segs
                a_mid = ((i + 0.5) / segs) * math.tau
                if open_front and math.cos(a_mid) > 0.65:
                    continue
                bm.faces.new((rings[r][i], rings[r][ni], rings[r + 1][ni], rings[r + 1][i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        for poly in me.polygons:
            poly.use_smooth = True
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        obj.data.materials.append(mat)
        created.append(obj)
        return obj

    # Head sphere
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.115, location=(0.0, 0.0, 1.44))
    head = bpy.context.active_object
    head.name = "Demo_Head"
    head.scale = (0.94, 1.0, 1.08)
    bpy.ops.object.transform_apply(scale=True)
    for poly in head.data.polygons:
        poly.use_smooth = True
    head.data.materials.append(mat_body)
    created.append(head)

    # Inner dress quad shell
    _lathe(
        "Demo_Inner_Dress",
        [
            (1.28, 0.11, 0.09, 0.0),
            (1.10, 0.14, 0.11, 0.0),
            (0.95, 0.11, 0.09, 0.0),
            (0.76, 0.22, 0.19, 0.06),
            (0.42, 0.33, 0.28, 0.10),
        ],
        28,
        mat_dress,
    )

    # Waist corset
    _lathe(
        "Demo_Waist_Corset",
        [
            (1.06, 0.145, 0.118, 0.0),
            (0.95, 0.128, 0.106, 0.0),
            (0.86, 0.156, 0.130, 0.0),
        ],
        28,
        mat_corset,
    )

    # Outer open-front robe
    _lathe(
        "Demo_Outer_Robe",
        [
            (1.30, 0.21, 0.17, 0.0),
            (1.12, 0.23, 0.19, 0.0),
            (0.84, 0.28, 0.23, 0.02),
            (0.54, 0.37, 0.31, 0.04),
        ],
        28,
        mat_robe,
        open_front=True,
    )

    # Stylized crown hair strands
    bm_hair = bmesh.new()
    strands = 16
    for s in range(strands):
        ang = (s / strands) * math.tau
        is_front = math.cos(ang) > 0.45
        length = 0.24 if is_front else 0.56 + (s % 3) * 0.05
        rings = []
        for step in range(8):
            t = step / 7.0
            rad = 0.125 + t * (0.02 if is_front else 0.075)
            half_w = 0.028 * (1.0 - t * 0.55)
            z = 1.54 - t * length
            cx, cy = math.sin(ang) * rad, -math.cos(ang) * rad
            tx, ty = math.cos(ang) * half_w, math.sin(ang) * half_w
            rings.append((bm_hair.verts.new((cx - tx, cy - ty, z)), bm_hair.verts.new((cx + tx, cy + ty, z))))
        for r in range(len(rings) - 1):
            bm_hair.faces.new((rings[r][0], rings[r][1], rings[r + 1][1], rings[r + 1][0]))
    bmesh.ops.recalc_face_normals(bm_hair, faces=bm_hair.faces[:])
    hair_me = bpy.data.meshes.new("Demo_Hair_Strands")
    bm_hair.to_mesh(hair_me)
    bm_hair.free()
    for poly in hair_me.polygons:
        poly.use_smooth = True
    hair_obj = bpy.data.objects.new("Demo_Hair_Strands", hair_me)
    bpy.context.scene.collection.objects.link(hair_obj)
    hair_obj.data.materials.append(mat_hair)
    created.append(hair_obj)
    return created


def _configure_preview_denoising(cycles, device: str) -> None:
    # A GPU backend alone does not guarantee an available denoiser.
    if getattr(_cycles, "with_openimagedenoise", False):
        cycles.use_denoising = True
    elif device == "OPTIX":
        cycles.denoiser = "OPTIX"
        cycles.use_denoising = True
    else:
        cycles.use_denoising = False


def _setup_studio_render(scene: bpy.types.Scene, res: int, samples: int) -> tuple[str, bpy.types.Object]:
    world = bpy.data.worlds.new("StudioPreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg is not None:
        bg.inputs[0].default_value = (0.075, 0.102, 0.145, 1.0)
        bg.inputs[1].default_value = 0.65

    device = configure_cycles(scene)
    scene.cycles.samples = max(4, samples)
    _configure_preview_denoising(scene.cycles, device)
    scene.render.image_settings.file_format = "PNG"
    scene.render.resolution_x = res
    scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"

    for name, loc, energy, size, color in (
        ("StudioKey", (-2.2, -2.8, 3.0), 420.0, 3.0, (1.0, 0.92, 0.84)),
        ("StudioFill", (2.2, -2.2, 1.7), 190.0, 2.8, (0.80, 0.87, 1.0)),
        ("StudioRim", (-0.3, 2.5, 2.3), 360.0, 2.4, (0.84, 0.88, 1.0)),
    ):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name=name, object_data=ldata)
        scene.collection.objects.link(lobj)
        lobj.location = loc
        lobj.rotation_euler = (Vector((0.0, 0.0, 0.95)) - lobj.location).to_track_quat("-Z", "Y").to_euler()

    cdata = bpy.data.cameras.new(name="StudioCam")
    cdata.type = "ORTHO"
    cam = bpy.data.objects.new(name="StudioCam", object_data=cdata)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return device, cam


def _world_bounds(mesh_objs: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    mins = Vector((1e9, 1e9, 1e9))
    maxs = Vector((-1e9, -1e9, -1e9))
    for obj in mesh_objs:
        for corner in obj.bound_box:
            pt = obj.matrix_world @ Vector(corner)
            mins.x, mins.y, mins.z = min(mins.x, pt.x), min(mins.y, pt.y), min(mins.z, pt.z)
            maxs.x, maxs.y, maxs.z = max(maxs.x, pt.x), max(maxs.y, pt.y), max(maxs.z, pt.z)
    if mins.x > maxs.x:
        return Vector((-0.5, -0.5, 0.0)), Vector((0.5, 0.5, 1.6))
    return mins, maxs


def action_probe(out_dir: Path) -> dict:
    scene = bpy.context.scene
    device = configure_cycles(scene)
    prefs = bpy.context.preferences.addons.get("cycles")
    compute_type = prefs.preferences.compute_device_type if prefs else "CPU"
    payload = {
        "ok": True,
        "blender_version": bpy.app.version_string,
        "cycles_device": device,
        "compute_device_type": compute_type,
        "python_version": sys.version.split()[0],
    }
    (out_dir / "probe.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def action_render_preview(input_path: str, out_dir: Path, res: int, samples: int) -> dict:
    t0 = time.perf_counter()
    source_kind = "procedural_open_demo"
    if input_path:
        src = Path(input_path)
        if not src.is_file():
            raise FileNotFoundError(f"Input asset not found: {src}")
        load_scene_file(src)
        source_kind = src.name
    else:
        _build_open_demo_scene()

    junk = set(junk_objects(bpy.context.scene.objects))
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.visible_get() and o not in junk]
    if not mesh_objs:
        raise RuntimeError("No visible mesh objects found in scene")

    part_reports = [inspect_mesh_object(obj) for obj in sorted(mesh_objs, key=lambda o: o.name)]
    total_faces = sum(r.get("faces_raw", 0) for r in part_reports)
    total_verts = sum(r.get("verts_raw", r.get("welded_verts", 0)) for r in part_reports)
    total_quads = sum(int(round(r.get("faces_raw", 0) * r.get("raw_quad_ratio", 0.0))) for r in part_reports)
    non_manifold = sum(r.get("welded_non_manifold_edges", 0) for r in part_reports)
    quad_pct = round(100.0 * total_quads / max(1, total_faces), 2)

    mins, maxs = _world_bounds(mesh_objs)
    center = (mins + maxs) * 0.5
    span = max(maxs.x - mins.x, maxs.y - mins.y, maxs.z - mins.z, 0.2)

    device, cam = _setup_studio_render(bpy.context.scene, res=res, samples=samples)
    views = {}
    camera_presets = (
        ("front", (0.0, -1.0, 0.08)),
        ("three_quarter", (-0.68, -0.73, 0.14)),
        ("back", (0.18, 1.0, 0.10)),
    )
    for label, direction in camera_presets:
        dvec = Vector(direction).normalized()
        cam.location = center + dvec * (span * 2.6)
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = span * 1.18
        png_path = out_dir / f"preview_{label}.png"
        bpy.context.scene.render.filepath = str(png_path)
        bpy.ops.render.render(write_still=True)
        views[label] = png_path.name

    payload = {
        "ok": True,
        "source": source_kind,
        "blender_version": bpy.app.version_string,
        "cycles_device": device,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "summary": {
            "mesh_count": len(mesh_objs),
            "vertex_count": total_verts,
            "face_count": total_faces,
            "quad_pct": quad_pct,
            "non_manifold_edges": non_manifold,
            "bbox_size": [round(maxs.x - mins.x, 4), round(maxs.y - mins.y, 4), round(maxs.z - mins.z, 4)],
        },
        "parts": [
            {
                "name": r.get("name", ""),
                "faces": r.get("faces_raw", 0),
                "quad_pct": round(100.0 * r.get("raw_quad_ratio", 0.0), 2),
                "non_manifold_edges": r.get("welded_non_manifold_edges", 0),
            }
            for r in part_reports
        ],
        "renders": views,
    }
    (out_dir / "preview_report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def main() -> int:
    args = _parse_args()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.action == "probe":
        result = action_probe(out_dir)
    else:
        result = action_render_preview(args.input, out_dir, res=args.res, samples=args.samples)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
