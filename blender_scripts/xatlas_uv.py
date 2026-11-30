# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a common xatlas UV map and write it to the original Blender corners."""

import importlib
import os
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.uv_backends import XATLAS_PADDING, XATLAS_VERSION, XAtlasProfile


def load_xatlas():
    site = os.environ.get("HELLO_3DNEKO_XATLAS_SITE", "").strip()
    if site:
        sys.path.insert(0, str(Path(site).resolve(strict=True)))
    try:
        module = importlib.import_module("xatlas")
    except ImportError as exc:
        raise RuntimeError(f"xatlas_unavailable: install xatlas {XATLAS_VERSION} for Blender Python") from exc
    finally:
        if site:
            sys.path.pop(0)
    if getattr(module, "__version__", None) != XATLAS_VERSION:
        raise RuntimeError(f"xatlas_unavailable: expected xatlas {XATLAS_VERSION}")
    return module


def _mesh_input(obj):
    data = obj.data
    data.calc_loop_triangles()
    vertices = np.empty((len(data.vertices), 3), dtype=np.float32)
    data.vertices.foreach_get("co", vertices.ravel())
    matrix = np.asarray(obj.matrix_world, dtype=np.float64)
    vertices = (vertices @ matrix[:3, :3].T + matrix[:3, 3]).astype(np.float32)
    triangles = np.empty((len(data.loop_triangles), 3), dtype=np.int32)
    loops = np.empty_like(triangles)
    data.loop_triangles.foreach_get("vertices", triangles.ravel())
    data.loop_triangles.foreach_get("loops", loops.ravel())
    if not len(triangles) or not np.isfinite(vertices).all():
        raise RuntimeError(f"xatlas_invalid_mesh: {obj.name}")
    return vertices, triangles.astype(np.uint32), loops


def _rebuild_corners(obj, triangles, loops, result, assignments):
    mapping, indices, coords = result
    atlas_ids, chart_ids = assignments
    if not np.array_equal(mapping[indices], triangles):
        raise RuntimeError(f"xatlas_invalid_mapping: {obj.name} has changed triangles")
    if not np.isfinite(coords).all() or np.any(atlas_ids[indices] != 0) or np.any(chart_ids[indices] < 0):
        skipped = np.count_nonzero(np.any((atlas_ids[indices] != 0) | (chart_ids[indices] < 0), axis=1))
        raise RuntimeError(f"xatlas_invalid_mapping: {obj.name} has {skipped} unassigned triangles")
    values = coords[indices].reshape(-1, 2)
    loop_ids = loops.ravel()
    corners = np.empty((len(obj.data.loops), 2), dtype=np.float32)
    corners[loop_ids] = values
    if not np.allclose(corners[loop_ids], values, rtol=0, atol=1e-7):
        raise RuntimeError(f"xatlas_polygon_seam: {obj.name} has a UV seam through a polygon diagonal")
    return corners


def _surface_area(triangles):
    a, b = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    if triangles.shape[-1] == 2:
        return float(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum() * 0.5)
    return float(np.linalg.norm(np.cross(a, b), axis=1).sum() * 0.5)


def _polygon_charts(obj, points, triangles, loops):
    import bpy

    if obj.data.users > 1:
        obj.data = obj.data.copy()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=1.15)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    uv = np.empty((len(obj.data.loops), 2), dtype=np.float32)
    obj.data.uv_layers.active.uv.foreach_get("vector", uv.ravel())
    keys = np.column_stack((triangles.ravel(), uv[loops.ravel()]))
    distinct, mapping = np.unique(keys, axis=0, return_inverse=True)
    surface_area, uv_area = _surface_area(points[triangles]), _surface_area(uv[loops])
    if uv_area <= 0 or surface_area <= 0:
        raise RuntimeError(f"xatlas_invalid_mesh: {obj.name} has zero surface or chart area")
    return (distinct[:, 1:] * np.sqrt(surface_area / uv_area)).astype(np.float32), mapping.reshape(-1, 3).astype(np.uint32)


def _generate(backend, objects, profile, *, use_polygon_charts):
    atlas = backend.Atlas()
    inputs = []
    areas = []
    for obj in objects:
        vertices, triangles, loops = _mesh_input(obj)
        area = _surface_area(vertices[triangles])
        if area <= 0:
            raise RuntimeError(f"xatlas_invalid_mesh: {obj.name} has no surface area")
        areas.append(area)
        if use_polygon_charts:
            uv, triangles = _polygon_charts(obj, vertices, triangles, loops)
            atlas.add_uv_mesh(uv, triangles)
        else:
            atlas.add_mesh(vertices, triangles)
        inputs.append((obj, triangles, loops))
    if profile.texels_per_unit > profile.resolution / np.sqrt(sum(areas)):
        raise RuntimeError("xatlas_density_overflow: requested world surface area exceeds the pixel budget")
    options = backend.PackOptions()
    options.resolution = profile.resolution
    options.padding = XATLAS_PADDING
    options.texels_per_unit = profile.texels_per_unit
    options.bruteForce = True
    options.blockAlign = True
    options.bilinear = True
    charts = backend.ChartOptions()
    charts.fix_winding = True
    atlas.generate(chart_options=charts, pack_options=options)
    if atlas.atlas_count != 1:
        raise RuntimeError(f"xatlas_multiple_atlases: {atlas.atlas_count} pages at fixed density {profile.texels_per_unit:g}")
    if (atlas.width, atlas.height) != (profile.resolution, profile.resolution):
        raise RuntimeError(f"xatlas_wrong_resolution: {atlas.width}x{atlas.height}")
    corners = [
        _rebuild_corners(obj, triangles, loops, atlas[i], atlas.get_mesh_vertex_assignment(i))
        for i, (obj, triangles, loops) in enumerate(inputs)
    ]
    density = {}
    for (obj, _, loops), coordinates, area in zip(inputs, corners, areas):
        measured = profile.resolution * np.sqrt(_surface_area(coordinates[loops]) / area)
        if measured < 0.95 * profile.texels_per_unit:
            raise RuntimeError(f"xatlas_density_clamped: {obj.name} packed at {measured:.2f} texels per unit, "
                               f"below {profile.texels_per_unit:g} requested")
        density[obj.name] = round(float(measured), 3)
    return atlas, options, corners, density


def unwrap_xatlas(objects, profile: XAtlasProfile):
    if not objects:
        raise RuntimeError("xatlas_invalid_mesh: no mesh surfaces")
    backend = load_xatlas()
    chart_source = "xatlas"
    try:
        atlas, options, corners, density = _generate(backend, objects, profile, use_polygon_charts=False)
    except RuntimeError as error:
        if not str(error).startswith(("xatlas_multiple_atlases", "xatlas_polygon_seam", "xatlas_density_clamped")):
            raise
        atlas, options, corners, density = _generate(backend, objects, profile, use_polygon_charts=True)
        chart_source = "blender_polygon_charts"
    for obj, coordinates in zip(objects, corners):
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        layer = obj.data.uv_layers.active or obj.data.uv_layers.new(name="UVMap")
        layer.uv.foreach_set("vector", coordinates.ravel())
        layer.active_render = True
        obj.data.update()
    return {
        "version": XATLAS_VERSION, "atlas_count": atlas.atlas_count, "width": atlas.width, "height": atlas.height,
        "padding": options.padding, "texels_per_unit": float(atlas.texels_per_unit),
        "bruteForce": options.bruteForce, "blockAlign": options.blockAlign, "bilinear": options.bilinear,
        "chart_source": chart_source, "chart_count": atlas.chart_count,
        "effective_texels_per_unit_by_part": density,
        "xatlas_utilization": float(atlas.get_utilization(0)),
    }


if __name__ == "__main__":
    load_xatlas()
    print(f"xatlas {XATLAS_VERSION} ready")
