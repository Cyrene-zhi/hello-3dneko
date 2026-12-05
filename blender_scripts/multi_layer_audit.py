# SPDX-License-Identifier: GPL-3.0-or-later
"""Generic multi-layer mesh/garment inter-layer contact & penetration auditor.

Uses evaluated world-space BVHTree triangle overlaps and outward-oriented inner-surface
normals to quantify peak inter-layer penetration (in mm) and localize worst contact points
across static or posed multi-layer 3D assets.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cloth_rig_inspector import map_humanoid_skeleton
from cloth_rig_validator import _apply_stress_pose, _reset_pose


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asset", required=True, type=Path, help="Input .blend, .glb, or .gltf scene")
    p.add_argument(
        "--layer-pair",
        action="append",
        required=True,
        help="Layer pair in 'OUTER_OBJ:INNER_OBJ' format (may be repeated)",
    )
    p.add_argument(
        "--poses",
        default="rest,arms_up,torso_twist,deep_squat,stride",
        help="Comma-separated stress poses (falls back to 'rest' if no humanoid armature is present)",
    )
    p.add_argument("--threshold-mm", type=float, default=8.0, help="Max allowed inter-layer penetration in mm")
    p.add_argument("--min-depth-mm", type=float, default=0.05, help="Noise floor below which contacts are ignored")
    p.add_argument("--top-k", type=int, default=18, help="Max worst penetration points to report per pair")
    p.add_argument("--out-json", type=Path, default=None, help="Optional JSON report output path")
    return p.parse_args(argv)


def _load_asset(asset: Path) -> None:
    suf = asset.suffix.lower()
    if suf == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(asset), load_ui=False)
    elif suf in {".glb", ".gltf"}:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        if "disable_bone_shape" in bpy.ops.import_scene.gltf.get_rna_type().properties:
            bpy.ops.import_scene.gltf(filepath=str(asset), disable_bone_shape=True)
        else:
            bpy.ops.import_scene.gltf(filepath=str(asset))
    else:
        raise ValueError(f"Unsupported asset extension: {asset.suffix}")


def _parse_layer_pairs(raw_pairs: list[str]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for raw in raw_pairs:
        if ":" not in raw:
            raise ValueError(f"Invalid --layer-pair {raw!r}; expected 'OUTER:INNER'")
        outer, inner = (part.strip() for part in raw.split(":", 1))
        if not outer or not inner:
            raise ValueError(f"Invalid --layer-pair {raw!r}; both outer and inner names are required")
        pairs.append((outer, inner))
    return pairs


def _evaluated_geometry(obj: bpy.types.Object) -> tuple[list[Vector], list[tuple[int, int, int]], BVHTree, Vector]:
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(deps)
    mesh = eval_obj.to_mesh()
    try:
        mesh.calc_loop_triangles()
        mw = eval_obj.matrix_world
        pts = [mw @ v.co for v in mesh.vertices]
        tris = [tuple(t.vertices) for t in mesh.loop_triangles]
    finally:
        eval_obj.to_mesh_clear()

    bvh = BVHTree.FromPolygons(pts, tris, all_triangles=True)
    if pts:
        centroid = sum(pts, Vector((0.0, 0.0, 0.0))) / float(len(pts))
    else:
        centroid = Vector((0.0, 0.0, 0.0))
    return pts, tris, bvh, centroid


def measure_layer_contact(
    outer_geom: tuple[list[Vector], list[tuple[int, int, int]], BVHTree, Vector],
    inner_geom: tuple[list[Vector], list[tuple[int, int, int]], BVHTree, Vector],
    *,
    min_depth_m: float = 0.00005,
    top_k: int = 18,
) -> dict[str, Any]:
    """Measure directional penetration of an outer mesh shell into an inner mesh shell."""
    outer_pts, outer_tris, outer_bvh, _ = outer_geom
    _, _, inner_bvh, inner_centroid = inner_geom

    overlaps = outer_bvh.overlap(inner_bvh)
    sampled_verts = {vi for tri_idx, _ in overlaps for vi in outer_tris[tri_idx]}

    depths: list[tuple[float, int, Vector, Vector]] = []
    for vi in sampled_verts:
        p = outer_pts[vi]
        nearest, normal, _, _ = inner_bvh.find_nearest(p)
        if nearest is None or normal is None:
            continue
        # Orient inner-surface normal outward relative to the inner shell's local radial axis
        radial = Vector((nearest.x - inner_centroid.x, nearest.y - inner_centroid.y, 0.0))
        if radial.length < 1e-6:
            radial = nearest - inner_centroid
        if radial.length >= 1e-6 and normal.dot(radial.normalized()) < 0.0:
            normal = -normal
        depth = (nearest - p).dot(normal)
        if depth > min_depth_m:
            depths.append((depth, vi, p, normal))

    depths.sort(key=lambda row: row[0], reverse=True)
    worst = [
        {
            "depth_mm": round(d * 1000.0, 2),
            "vertex": vi,
            "point": [round(float(c), 5) for c in pt],
            "normal": [round(float(c), 5) for c in nrm],
        }
        for d, vi, pt, nrm in depths[: max(1, top_k)]
    ]
    return {
        "triangle_pairs": len(overlaps),
        "sampled_outer_verts": len(sampled_verts),
        "penetrating_sampled_verts": len(depths),
        "peak_mm": worst[0]["depth_mm"] if worst else 0.0,
        "worst": worst,
    }


def audit_multi_layer_asset(
    asset: Path,
    layer_pairs: list[tuple[str, str]],
    *,
    poses: list[str],
    threshold_mm: float = 8.0,
    min_depth_mm: float = 0.05,
    top_k: int = 18,
) -> dict[str, Any]:
    _load_asset(asset)

    needed_names = sorted({name for pair in layer_pairs for name in pair})
    mesh_objs: dict[str, bpy.types.Object] = {}
    for name in needed_names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "MESH":
            available = sorted(o.name for o in bpy.context.scene.objects if o.type == "MESH")
            raise ValueError(f"Mesh object {name!r} not found; available meshes: {available}")
        mesh_objs[name] = obj

    arm = next((o for o in bpy.context.scene.objects if o.type == "ARMATURE"), None)
    skel_map = None
    active_poses = ["rest"]
    if arm is not None:
        try:
            skel_map = map_humanoid_skeleton(arm)
            active_poses = [p.strip() for p in poses if p.strip()] or ["rest"]
        except Exception:
            skel_map = None
            active_poses = ["rest"]

    pose_reports: dict[str, dict[str, Any]] = {}
    overall_peak_mm = 0.0
    min_depth_m = max(0.0, min_depth_mm) / 1000.0

    for pose_name in active_poses:
        if arm is not None and skel_map is not None:
            _reset_pose(arm)
            if pose_name != "rest":
                _apply_stress_pose(arm, skel_map, pose_name)
            bpy.context.view_layer.update()

        geoms = {name: _evaluated_geometry(obj) for name, obj in mesh_objs.items()}
        pair_results: dict[str, Any] = {}
        pose_peak_mm = 0.0
        for outer_name, inner_name in layer_pairs:
            res = measure_layer_contact(
                geoms[outer_name],
                geoms[inner_name],
                min_depth_m=min_depth_m,
                top_k=top_k,
            )
            res["passed"] = bool(res["peak_mm"] <= threshold_mm)
            pair_results[f"{outer_name}:{inner_name}"] = res
            pose_peak_mm = max(pose_peak_mm, float(res["peak_mm"]))

        pose_reports[pose_name] = {
            "peak_mm": round(pose_peak_mm, 2),
            "passed": bool(pose_peak_mm <= threshold_mm),
            "pairs": pair_results,
        }
        overall_peak_mm = max(overall_peak_mm, pose_peak_mm)

    if arm is not None:
        _reset_pose(arm)

    return {
        "asset": asset.name,
        "has_humanoid_armature": bool(arm is not None and skel_map is not None),
        "threshold_mm": threshold_mm,
        "overall_peak_mm": round(overall_peak_mm, 2),
        "passed": bool(overall_peak_mm <= threshold_mm),
        "layer_pairs": [f"{a}:{b}" for a, b in layer_pairs],
        "poses": pose_reports,
    }


def main() -> int:
    args = _parse_args()
    pairs = _parse_layer_pairs(args.layer_pair)
    poses = [p.strip() for p in args.poses.split(",") if p.strip()]
    report = audit_multi_layer_asset(
        args.asset,
        pairs,
        poses=poses,
        threshold_mm=args.threshold_mm,
        min_depth_mm=args.min_depth_mm,
        top_k=args.top_k,
    )
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
