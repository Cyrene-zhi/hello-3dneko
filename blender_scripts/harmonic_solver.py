"""Sparse Gauss-Seidel solver with an optional, dependency-free native kernel."""

import ctypes
from functools import lru_cache

import numpy as np

from hotloop_native import native_library


@lru_cache(maxsize=1)
def _native_kernel():
    library = native_library()
    if library is None:
        return None
    solve = library.neko_harmonic_sweep_v1
    indices = np.ctypeslib.ndpointer(dtype=np.uintp, ndim=1, flags="C_CONTIGUOUS")
    doubles = np.ctypeslib.ndpointer(dtype=np.float64, ndim=1, flags="C_CONTIGUOUS")
    solve.argtypes = [
        ctypes.c_size_t, ctypes.c_size_t, doubles, indices, indices, doubles,
        doubles, ctypes.c_size_t, indices, indices, doubles,
    ]
    solve.restype = None
    return solve


def solve_scalar_harmonic(edge_w, welded_groups, pin_dict, init_vals, passes=160):
    """Keep the original row update order and synchronize seams after each sweep."""
    val = [pin_dict.get(i, value) for i, value in enumerate(init_vals)]
    if not val or passes <= 0:
        return val

    rows = []
    for vi, neighbors in sorted(edge_w.items()):
        if 0 <= vi < len(val) and vi not in pin_dict and neighbors:
            total = sum(weight for _, weight in neighbors)
            if total == 0:
                raise ZeroDivisionError("harmonic row has zero total weight")
            rows.append((vi, neighbors, total))
    seams = []
    for group in welded_groups:
        free = [vi for vi in group if vi not in pin_dict]
        if free:
            pins = [pin_dict[vi] for vi in group if vi in pin_dict]
            seams.append((free, sum(pins) / len(pins) if pins else None))

    native = _native_kernel()
    if native is not None and not any(mean is not None and np.isnan(mean) for _, mean in seams):
        return _solve_native(native, val, rows, seams, passes)

    for _ in range(passes):
        for vi, neighbors, total in rows:
            numerator = 0.0
            for neighbor, weight in neighbors:
                numerator += weight * val[neighbor]
            val[vi] = numerator / total
        for free, pinned_mean in seams:
            mean = sum(val[vi] for vi in free) / len(free) if pinned_mean is None else pinned_mean
            for vi in free:
                val[vi] = mean
    return val


def _solve_native(native, val, rows, seams, passes):
    row_offsets = [0]
    active = iter(rows)
    row = next(active, None)
    columns = []
    weights = []
    totals = np.zeros(len(val))
    for vi in range(len(val)):
        if row is not None and row[0] == vi:
            _, neighbors, totals[vi] = row
            for neighbor, weight in neighbors:
                if not -len(val) <= neighbor < len(val):
                    raise IndexError("harmonic neighbor outside field")
                columns.append(neighbor % len(val))
                weights.append(weight)
            row = next(active, None)
        row_offsets.append(len(columns))

    seam_offsets = [0]
    seam_vertices = []
    seam_values = []
    for free, pinned_mean in seams:
        for vi in free:
            if not -len(val) <= vi < len(val):
                raise IndexError("harmonic seam outside field")
            seam_vertices.append(vi % len(val))
        seam_offsets.append(len(seam_vertices))
        seam_values.append(np.nan if pinned_mean is None else pinned_mean)

    values = np.asarray(val, dtype=np.float64)
    native(
        len(values), passes, values,
        np.asarray(row_offsets, dtype=np.uintp),
        np.asarray(columns, dtype=np.uintp),
        np.asarray(weights, dtype=np.float64), totals,
        len(seams),
        np.asarray(seam_offsets, dtype=np.uintp),
        np.asarray(seam_vertices, dtype=np.uintp),
        np.asarray(seam_values, dtype=np.float64),
    )
    return values.tolist()
