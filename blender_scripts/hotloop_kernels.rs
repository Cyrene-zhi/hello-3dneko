// SPDX-License-Identifier: GPL-3.0-or-later
use std::slice;

type Point = [f64; 2];

fn signed_area(points: &[Point]) -> f64 {
    if points.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0;
    for (a, b) in points.iter().zip(points.iter().cycle().skip(1)) {
        sum += a[0] * b[1] - b[0] * a[1];
    }
    0.5 * sum
}

fn clip_area(mut subject: [Point; 3], mut clip: [Point; 3]) -> f64 {
    if signed_area(&subject) < 0.0 {
        subject.swap(1, 2);
    }
    if signed_area(&clip) < 0.0 {
        clip.swap(1, 2);
    }

    // Each input vertex can emit at most two output vertices per clip edge.
    let mut vertices = [[0.0; 2]; 24];
    vertices[..3].copy_from_slice(&subject);
    let mut count = 3;
    for (&[cx1, cy1], &[cx2, cy2]) in clip.iter().zip(clip.iter().cycle().skip(1)) {
        if count == 0 {
            return 0.0;
        }
        let inside = |[x, y]: Point| (cx2 - cx1) * (y - cy1) - (cy2 - cy1) * (x - cx1) >= -1e-11;
        let mut clipped = [[0.0; 2]; 24];
        let mut next_count = 0;
        let mut start = vertices[count - 1];
        let mut start_inside = inside(start);
        let (dcx, dcy) = (cx1 - cx2, cy1 - cy2);
        let n1 = cx1 * cy2 - cy1 * cx2;
        for &end in &vertices[..count] {
            let end_inside = inside(end);
            if end_inside != start_inside {
                let (dpx, dpy) = (start[0] - end[0], start[1] - end[1]);
                let denom = dcx * dpy - dcy * dpx;
                if denom.abs() > 1e-15 {
                    let n2 = start[0] * end[1] - start[1] * end[0];
                    clipped[next_count] =
                        [(n1 * dpx - n2 * dcx) / denom, (n1 * dpy - n2 * dcy) / denom];
                    next_count += 1;
                }
            }
            if end_inside {
                clipped[next_count] = end;
                next_count += 1;
            }
            start = end;
            start_inside = end_inside;
        }
        vertices = clipped;
        count = next_count;
    }
    signed_area(&vertices[..count]).abs()
}

/// Compute overlap for each pair of triangle indices.
///
/// # Safety
/// The input arrays and writable result must have the lengths given by the
/// counts and may not alias. Each pair must index valid triangles.
#[no_mangle]
pub unsafe extern "C" fn neko_clip_triangle_pairs_v1(
    triangles: *const [Point; 3],
    triangle_count: usize,
    pairs: *const [usize; 2],
    pair_count: usize,
    areas: *mut f64,
) {
    let triangles = slice::from_raw_parts(triangles, triangle_count);
    let pairs = slice::from_raw_parts(pairs, pair_count);
    let areas = slice::from_raw_parts_mut(areas, pair_count);
    for (&[a, b], area) in pairs.iter().zip(areas) {
        *area = clip_area(triangles[a], triangles[b]);
    }
}

/// Apply the ordered sparse row sweeps and weld synchronization in place.
///
/// # Safety
/// The caller must provide contiguous arrays with the lengths given by the
/// counts and terminal offsets. Column and weld indices must be in bounds.
/// Arrays must remain alive throughout this call and may not alias values.
#[no_mangle]
pub unsafe extern "C" fn neko_harmonic_sweep_v1(
    vertex_count: usize,
    passes: usize,
    values: *mut f64,
    row_offsets: *const usize,
    columns: *const usize,
    weights: *const f64,
    weight_totals: *const f64,
    seam_count: usize,
    seam_offsets: *const usize,
    seam_vertices: *const usize,
    seam_values: *const f64,
) {
    let values = slice::from_raw_parts_mut(values, vertex_count);
    let row_offsets = slice::from_raw_parts(row_offsets, vertex_count + 1);
    let edge_count = row_offsets[vertex_count];
    let columns = slice::from_raw_parts(columns, edge_count);
    let weights = slice::from_raw_parts(weights, edge_count);
    let weight_totals = slice::from_raw_parts(weight_totals, vertex_count);
    let seam_offsets = slice::from_raw_parts(seam_offsets, seam_count + 1);
    let seam_vertices = slice::from_raw_parts(seam_vertices, seam_offsets[seam_count]);
    let seam_values = slice::from_raw_parts(seam_values, seam_count);

    for _ in 0..passes {
        for (vertex, offsets) in row_offsets.windows(2).enumerate() {
            let (start, end) = (offsets[0], offsets[1]);
            if start != end {
                let mut sum = 0.0;
                for (&column, &weight) in columns[start..end].iter().zip(&weights[start..end]) {
                    sum += weight * values[column];
                }
                values[vertex] = sum / weight_totals[vertex];
            }
        }
        for (seam, offsets) in seam_offsets.windows(2).enumerate() {
            let vertices = &seam_vertices[offsets[0]..offsets[1]];
            let pinned_mean = seam_values[seam];
            let mean = if pinned_mean.is_nan() {
                vertices.iter().map(|&vertex| values[vertex]).sum::<f64>() / vertices.len() as f64
            } else {
                pinned_mean
            };
            for &vertex in vertices {
                values[vertex] = mean;
            }
        }
    }
}
