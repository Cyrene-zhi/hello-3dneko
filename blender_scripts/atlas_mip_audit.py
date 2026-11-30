# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit chart isolation at the delivered resolution and its first two mip levels."""

import numpy as np


def _chart_ids(vertices, uv):
    parents = list(range(len(vertices)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    edges = {}
    for index, (triangle, coords) in enumerate(zip(vertices, uv)):
        keys = [(int(vertex), round(float(u), 6), round(float(v), 6))
                for vertex, (u, v) in zip(triangle, coords)]
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edge = tuple(sorted((keys[a], keys[b])))
            other = edges.setdefault(edge, index)
            if other != index:
                parents[root(index)] = root(other)
    _, ids = np.unique([root(index) for index in range(len(vertices))], return_inverse=True)
    return ids + 1


def _rasterize(triangles, charts, size):
    labels = np.zeros((size, size), dtype=np.int32)
    collisions = np.zeros_like(labels, dtype=bool)
    pixels = triangles * size
    for points, chart in zip(pixels, charts):
        a, b = points[1] - points[0], points[2] - points[0]
        if abs(a[0] * b[1] - a[1] * b[0]) < 1e-8:
            continue
        low = np.maximum(0, np.floor(points.min(axis=0)).astype(int))
        high = np.minimum(size, np.ceil(points.max(axis=0)).astype(int))
        if np.any(high <= low):
            continue
        xs = np.arange(low[0], high[0]) + 0.5
        ys = np.arange(low[1], high[1])[:, None] + 0.5
        signs = [(q[0] - p[0]) * (ys - p[1]) - (q[1] - p[1]) * (xs - p[0])
                 for p, q in zip(points, np.roll(points, -1, axis=0))]
        inside = np.logical_and.reduce([value >= 0 for value in signs]) | np.logical_and.reduce(
            [value <= 0 for value in signs]
        )
        region = np.s_[low[1]:high[1], low[0]:high[0]]
        tile = labels[region]
        collisions[region] |= inside & (tile != 0) & (tile != chart)
        tile[inside] = chart
    return labels, int(collisions.sum())


def audit_mip_labels(labels):
    size = len(labels)
    exterior = np.pad(labels, 1)
    boundary_y, boundary_x = np.nonzero((labels > 0) & (
        (labels != exterior[:-2, 1:-1]) | (labels != exterior[2:, 1:-1]) |
        (labels != exterior[1:-1, :-2]) | (labels != exterior[1:-1, 2:])
    ))
    chart = labels[boundary_y, boundary_x]
    levels = []
    for level in (1, 2):
        step = 2 ** level
        blocks = labels.reshape(size // step, step, size // step, step)
        maximum = blocks.max(axis=(1, 3))
        minimum = np.where(blocks > 0, blocks, np.iinfo(np.int32).max).min(axis=(1, 3))
        mixed = (maximum > 0) & (minimum != maximum)
        y0 = np.floor((boundary_y + 0.5) / step - 0.5).astype(int)
        x0 = np.floor((boundary_x + 0.5) / step - 0.5).astype(int)
        foreign = np.zeros(len(chart), dtype=bool)
        for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1)):
            y = np.clip(y0 + dy, 0, size // step - 1)
            x = np.clip(x0 + dx, 0, size // step - 1)
            top = maximum[y, x]
            foreign |= (top > 0) & ((top != chart) | (minimum[y, x] != chart))
        levels.append({"level": level, "size": size // step, "mixed_box_blocks": int(mixed.sum()),
                       "foreign_bilinear_boundary_samples": int(foreign.sum())})
    return levels


def audit_atlas_mips(mesh, size):
    mesh.calc_loop_triangles()
    positions = np.empty((len(mesh.vertices), 3), dtype=np.float32)
    uv = np.empty((len(mesh.loops), 2), dtype=np.float32)
    triangles = np.empty((len(mesh.loop_triangles), 3), dtype=np.int32)
    loops = np.empty_like(triangles)
    mesh.uv_layers.active.uv.foreach_get("vector", uv.ravel())
    mesh.vertices.foreach_get("co", positions.ravel())
    mesh.loop_triangles.foreach_get("vertices", triangles.ravel())
    mesh.loop_triangles.foreach_get("loops", loops.ravel())
    corner_uv = uv[loops]
    # GLB splits vertex indices at material and normal breaks. UV connectivity
    # still spans those breaks when the shared geometric edge and its UVs agree.
    _, colocated = np.unique(np.round(positions.astype(np.float64), 6), axis=0, return_inverse=True)
    charts = _chart_ids(colocated[triangles], corner_uv)
    labels, collisions = _rasterize(corner_uv, charts, size)
    levels = audit_mip_labels(labels)
    coverage = 100.0 * np.count_nonzero(labels) / labels.size
    return {"resolution": size, "chart_count": int(charts.max()) if len(charts) else 0,
            "rasterized_coverage_pct": round(coverage, 4), "overlapping_chart_texels": collisions,
            "mip_levels": levels,
            "passed": bool(coverage and not collisions and not any(
                row["mixed_box_blocks"] or row["foreign_bilinear_boundary_samples"] for row in levels
            ))}
