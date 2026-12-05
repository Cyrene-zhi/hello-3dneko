# SPDX-License-Identifier: GPL-3.0-or-later
"""Relocate overlapping or zero-area UV triangles into empty atlas cells with local texel copy.

Fixes minor UV overlap / degenerate triangle artifacts introduced during exchange-format
triangulation while preserving the existing baked textures (Diffuse / Normal / ORM) untouched
across 99%+ of the atlas.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import bmesh
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from uv_bake_validator import inspect_uv_geometry


def _load_scene(path: Path) -> None:
    suf = path.suffix.lower()
    if suf == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    elif suf in {".glb", ".gltf"}:
        if "disable_bone_shape" in bpy.ops.import_scene.gltf.get_rna_type().properties:
            bpy.ops.import_scene.gltf(filepath=str(path), disable_bone_shape=True)
        else:
            bpy.ops.import_scene.gltf(filepath=str(path))
    elif suf == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif suf == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    else:
        raise ValueError(f"Unsupported 3D scene extension: {path.suffix}")


def _parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True, type=Path, help="Input .blend, .glb, or .gltf file")
    p.add_argument("--out", required=True, type=Path, help="Output .blend or .glb path")
    p.add_argument("--object", default="", help="Optional target mesh object name (defaults to largest mesh)")
    p.add_argument("--cell-size", type=int, default=32, help="Empty atlas patch cell size in pixels (default: 32)")
    p.add_argument("--padding", type=int, default=5, help="Inner bleed padding per patch cell in pixels (default: 5)")
    p.add_argument("--area-eps", type=float, default=2.1e-10, help="UV determinant threshold for zero-area triangles")
    p.add_argument("--report-json", type=Path, default=None, help="Optional JSON report output path")
    p.add_argument("--save-textures-dir", type=Path, default=None, help="Optional directory to save patched PNG maps")
    return p.parse_args(argv)


def _select_target_mesh(name: str) -> bpy.types.Object:
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("No mesh objects found in scene")
    if name:
        for obj in meshes:
            if obj.name == name:
                return obj
        raise ValueError(f"Mesh object {name!r} not found; available: {[m.name for m in meshes]}")
    return max(meshes, key=lambda o: len(o.data.polygons))


def _triangulate_preserving_diagonals(mesh: bpy.types.Mesh) -> None:
    mesh.calc_loop_triangles()
    desired: dict[int, list[set[int]]] = {}
    for tri in mesh.loop_triangles:
        desired.setdefault(tri.polygon_index, []).append(set(tri.vertices))

    bm = bmesh.new()
    bm.from_mesh(mesh)
    fixed, alternate, other = [], [], []
    for face in bm.faces:
        if len(face.verts) == 4 and face.index in desired and len(desired[face.index]) == 2:
            diagonal = desired[face.index][0].intersection(desired[face.index][1])
            current = {face.verts[0].index, face.verts[2].index}
            (fixed if diagonal == current else alternate).append(face)
        elif len(face.verts) > 4:
            other.append(face)
    for faces, method in ((fixed, "FIXED"), (alternate, "ALTERNATE"), (other, "BEAUTY")):
        if faces:
            bmesh.ops.triangulate(bm, faces=faces, quad_method=method, ngon_method="BEAUTY")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()


def _collect_linked_images(mesh_obj: bpy.types.Object) -> list[tuple[bpy.types.ShaderNodeTexImage, bpy.types.Image]]:
    pairs: list[tuple[bpy.types.ShaderNodeTexImage, bpy.types.Image]] = []
    for mat in mesh_obj.data.materials:
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image is not None:
                pairs.append((node, node.image))
    return pairs


def repair_uv_exchange_patches(
    mesh_obj: bpy.types.Object,
    *,
    cell_size: int = 32,
    padding: int = 5,
    area_eps: float = 2.1e-10,
    save_textures_dir: Path | None = None,
) -> dict[str, Any]:
    """Triangulate preserving diagonals and relocate overlapping/zero-area UV faces to empty atlas cells."""
    mesh = mesh_obj.data
    if not mesh.uv_layers.active:
        raise ValueError(f"Mesh {mesh_obj.name!r} has no active UV layer")

    _triangulate_preserving_diagonals(mesh)

    uv_layer = mesh.uv_layers.active.uv
    uvs = np.empty(len(uv_layer) * 2, dtype=np.float32)
    uv_layer.foreach_get("vector", uvs)
    uvs = uvs.reshape(-1, 2)

    loops = np.asarray([tuple(p.loop_indices) for p in mesh.polygons], dtype=np.int32)
    tri = uvs[loops]
    edge_a = tri[:, 1] - tri[:, 0]
    edge_b = tri[:, 2] - tri[:, 0]
    det = edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0]

    conflicts: set[tuple[int, int]] = set()
    before = inspect_uv_geometry(mesh_obj, overlap_faces=conflicts)

    defect: set[int] = set(np.flatnonzero(np.abs(det) <= area_eps).tolist())
    # Relocating the smaller-footprint triangle per overlapping pair resolves the overlap cleanly.
    for a, b in sorted(conflicts):
        if a not in defect and b not in defect:
            defect.add(a if abs(det[a]) <= abs(det[b]) else b)
    defect_list = sorted(defect)

    if not defect_list:
        return {
            "object": mesh_obj.name,
            "relocated_triangles": 0,
            "patched_textures": 0,
            "before": before,
            "after": before,
        }

    linked = _collect_linked_images(mesh_obj)
    if linked:
        atlas_w = max(int(img.size[0]) for _, img in linked)
        atlas_h = max(int(img.size[1]) for _, img in linked)
    else:
        atlas_w = atlas_h = 1024

    eff_cell = max(8, min(cell_size, atlas_w // 4, atlas_h // 4))
    eff_pad = max(1, min(padding, (eff_cell - 4) // 2))
    inner_span = eff_cell - 2 * eff_pad

    cols = atlas_w // eff_cell
    rows = atlas_h // eff_cell
    occupied = np.zeros((rows, cols), dtype=np.bool_)
    dims = np.array([atlas_w, atlas_h], dtype=np.float32)
    for t_uv in tri:
        lo = np.maximum(np.floor((dims * t_uv.min(axis=0) - eff_pad) / eff_cell).astype(int), 0)
        hi = np.minimum(
            np.floor((dims * t_uv.max(axis=0) + eff_pad) / eff_cell).astype(int),
            np.array([cols - 1, rows - 1], dtype=int),
        )
        occupied[lo[1] : hi[1] + 1, lo[0] : hi[0] + 1] = True

    vacant = np.argwhere(~occupied)
    if len(vacant) < len(defect_list):
        raise RuntimeError(
            f"Not enough vacant {eff_cell}x{eff_cell} atlas cells ({len(vacant)}) "
            f"for {len(defect_list)} defective triangles; try a smaller --cell-size."
        )

    valid = np.clip(np.arange(eff_cell) + 0.5 - eff_pad, 0.0, float(inner_span)) / float(inner_span)
    s, t = np.meshgrid(valid, valid)
    over = np.maximum(s + t, 1.0)
    s = s / over
    t = t / over

    positions: list[tuple[int, int, np.ndarray]] = []
    for face_id, (gy, gx) in zip(defect_list, vacant):
        dest = np.array([gx, gy], dtype=np.float32) * eff_cell
        mapping = tri[face_id]
        coords = mapping[0] + s[:, :, None] * (mapping[1] - mapping[0]) + t[:, :, None] * (mapping[2] - mapping[0])
        positive = bool(det[face_id] >= 0.0)
        p_lo = eff_pad
        p_hi = eff_pad + inner_span
        pts = np.array([[p_lo, p_lo], [p_hi, p_lo], [p_lo, p_hi]], dtype=np.float32)
        if not positive:
            pts = np.array([[p_lo, p_lo], [p_lo, p_hi], [p_hi, p_lo]], dtype=np.float32)
            coords = coords.transpose(1, 0, 2)
        uvs[loops[face_id]] = (pts + dest) / dims
        positions.append((int(gx), int(gy), coords))

    uv_layer.foreach_set("vector", uvs.ravel())
    mesh.update()

    after = inspect_uv_geometry(mesh_obj, overlap_faces=set())
    if after.get("uv_overlapping_tri_pairs", 0) != 0 or after.get("uv_zero_area_tris", 0) != 0:
        raise RuntimeError(f"Residual UV defects after exchange patch repair: {after}")

    patched_count = 0
    cloned_cache: dict[str, bpy.types.Image] = {}
    for node, src in linked:
        if src.name in cloned_cache:
            node.image = cloned_cache[src.name]
            continue
        w, h = int(src.size[0]), int(src.size[1])
        if w <= 0 or h <= 0:
            continue
        scale_x = w / float(atlas_w)
        scale_y = h / float(atlas_h)
        cell_w = max(2, int(round(eff_cell * scale_x)))
        cell_h = max(2, int(round(eff_cell * scale_y)))

        data = np.empty(w * h * 4, dtype=np.float32)
        src.pixels.foreach_get(data)
        data = data.reshape(h, w, 4)

        patches = []
        for gx, gy, coords in positions:
            # Resample coords if this texture has a different resolution than the primary atlas
            if cell_w != eff_cell or cell_h != eff_cell:
                ys = np.linspace(0, eff_cell - 1, cell_h).astype(np.int32)
                xs = np.linspace(0, eff_cell - 1, cell_w).astype(np.int32)
                c_grid = coords[np.ix_(ys, xs)]
            else:
                c_grid = coords
            px = np.clip(c_grid[:, :, 0] * w - 0.5, 0.0, w - 1.0001)
            py = np.clip(c_grid[:, :, 1] * h - 0.5, 0.0, h - 1.0001)
            ix = np.floor(px).astype(np.int32)
            iy = np.floor(py).astype(np.int32)
            fx = px - ix
            fy = py - iy
            ix1 = np.minimum(w - 1, ix + 1)
            iy1 = np.minimum(h - 1, iy + 1)
            block = (
                (1.0 - fx[:, :, None]) * ((1.0 - fy[:, :, None]) * data[iy, ix] + fy[:, :, None] * data[iy1, ix])
                + fx[:, :, None] * ((1.0 - fy[:, :, None]) * data[iy, ix1] + fy[:, :, None] * data[iy1, ix1])
            )
            patches.append((int(round(gx * eff_cell * scale_x)), int(round(gy * eff_cell * scale_y)), block))

        for x0, y0, block in patches:
            bh, bw = block.shape[:2]
            data[y0 : y0 + bh, x0 : x0 + bw] = block[: min(bh, h - y0), : min(bw, w - x0)]

        patched_img = bpy.data.images.new(f"{src.name} | exchange patches", w, h, alpha=True)
        patched_img.colorspace_settings.name = src.colorspace_settings.name
        patched_img.alpha_mode = src.alpha_mode
        patched_img.pixels.foreach_set(data.ravel())
        if save_textures_dir is not None:
            save_textures_dir.mkdir(parents=True, exist_ok=True)
            safe_stem = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in src.name).strip("_") or f"tex_{patched_count}"
            patched_img.filepath_raw = str(save_textures_dir / f"{safe_stem}_exchange.png")
            patched_img.file_format = "PNG"
            patched_img.save()
        patched_img.pack()
        node.image = patched_img
        cloned_cache[src.name] = patched_img
        patched_count += 1

    return {
        "object": mesh_obj.name,
        "atlas_size": [atlas_w, atlas_h],
        "cell_size": eff_cell,
        "relocated_triangles": len(defect_list),
        "patched_textures": patched_count,
        "before": before,
        "after": after,
    }


def main() -> int:
    args = _parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _load_scene(args.input)
    target = _select_target_mesh(args.object)

    report = repair_uv_exchange_patches(
        target,
        cell_size=args.cell_size,
        padding=args.padding,
        area_eps=args.area_eps,
        save_textures_dir=args.save_textures_dir,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix.lower() in {".glb", ".gltf"}:
        bpy.ops.export_scene.gltf(filepath=str(args.out), export_format="GLB")
    else:
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=str(args.out))

    if args.report_json is not None:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
