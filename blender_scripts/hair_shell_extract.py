"""Extract a root-to-tip control curve and gap probes from each welded hair shell."""

import heapq
import math

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from gap_coverage_validator import welded_surface


def _distances(graph, start):
    distances = [math.inf] * len(graph)
    distances[start] = 0.0
    pending = [(0.0, start)]
    while pending:
        distance, index = heapq.heappop(pending)
        if distance != distances[index]:
            continue
        for neighbor, length in graph[index]:
            candidate = distance + length
            if candidate < distances[neighbor]:
                distances[neighbor] = candidate
                heapq.heappush(pending, (candidate, neighbor))
    return np.array(distances)


def _extract_curve(coords, graph):
    end = int(_distances(graph, 0).argmax())
    from_end = _distances(graph, end)
    opposite = int(from_end.argmax())
    from_opposite = _distances(graph, opposite)
    span = float(from_end[opposite])
    if not math.isfinite(span) or span < 0.002 or len(coords) < 5:
        raise ValueError("Shell is too small or disconnected to recover a strand")
    longitudinal = 0.5 * (from_end - from_opposite + span) / span
    if coords[end, 2] < coords[opposite, 2]:
        longitudinal = 1.0 - longitudinal
    bins = np.clip((longitudinal * 24).astype(int), 0, 23)
    sections = [coords[bins == index] for index in np.unique(bins)]
    if len(sections) < 4:
        raise ValueError("Shell has fewer than four longitudinal sections")
    points = np.array([np.median(section, axis=0) for section in sections])
    offsets = np.gradient(points, axis=0)
    offsets /= np.maximum(1e-12, np.linalg.norm(offsets, axis=1)[:, None])
    widths = []
    for center, tangent, section in zip(points, offsets, sections):
        delta = section - center
        radial = delta - (delta @ tangent)[:, None] * tangent
        widths.append(2 * np.percentile(np.linalg.norm(radial, axis=1), 75))
    points[1:-1] = 0.25 * points[:-2] + 0.5 * points[1:-1] + 0.25 * points[2:]
    width = np.clip(widths, min(0.0016, span * 0.12), span * 0.12)
    return points, width, sections


def _surface_profile(points, sections):
    """Recover the broad axis and cross-sectional coverage of each source ribbon."""
    centers = points.copy()
    tangent = np.gradient(points, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1)[:, None], 1e-12)
    axes = []
    widths = []
    for i, (center, direction, section) in enumerate(zip(points, tangent, sections)):
        delta = section - center
        radial = delta - (delta @ direction)[:, None] * direction
        _, vectors = np.linalg.eigh(radial.T @ radial)
        lateral = vectors[:, -1]
        if axes and np.dot(axes[-1], lateral) < 0:
            lateral = -lateral
        if len(section) < 4:
            lateral = axes[-1] if axes else np.zeros(3)
        else:
            lower, upper = np.percentile(radial @ lateral, [3, 97])
            centers[i] = center + lateral * ((upper + lower) * 0.5)
        axes.append(lateral)
        widths.append(float(upper - lower) if len(section) >= 4 else np.nan)
    if not np.isfinite(widths).any():
        return points, np.zeros(len(points)), np.zeros_like(points)
    axis = np.asarray(axes)
    valid = np.flatnonzero(np.linalg.norm(axis, axis=1) > 0.1)
    if len(valid):
        for j in range(3):
            axis[:, j] = np.interp(np.arange(len(axis)), valid, axis[valid, j])
    width = np.array(widths)
    valid_widths = np.flatnonzero(np.isfinite(width))
    width[:] = np.interp(np.arange(len(width)), valid_widths, width[valid_widths])
    # Remove a bin's isolated jump without flattening the root or tip position.
    for _ in range(2):
        centers[1:-1] = 0.2 * centers[:-2] + 0.6 * centers[1:-1] + 0.2 * centers[2:]
        axis[1:-1] = 0.25 * axis[:-2] + 0.5 * axis[1:-1] + 0.25 * axis[2:]
        width[1:-1] = 0.25 * width[:-2] + 0.5 * width[1:-1] + 0.25 * width[2:]
    return centers, width, axis


def _tip_branches(coords, graph):
    """Separate substantial limbs that only meet near the crown."""
    z = coords[:, 2]
    height = float(np.ptp(z))
    if len(z) < 150 or height < 0.04:
        return []
    pending = set(np.flatnonzero(z <= z.min() + 0.72 * height).tolist())
    seeds = []
    while pending:
        branch = [min(pending)]
        pending.remove(branch[0])
        for index in branch:
            for neighbor, _ in graph[index]:
                if neighbor in pending:
                    pending.remove(neighbor)
                    branch.append(neighbor)
        if len(branch) >= max(18, 0.025 * len(z)) and np.ptp(z[branch]) >= 0.25 * height:
            seeds.append(branch)
    if len(seeds) < 2:
        return []

    # Extend each connected lower limb toward the roots along the source edges.
    distance = [math.inf] * len(z)
    owners = [-1] * len(z)
    queue = []
    for owner, seeds_for_owner in enumerate(seeds):
        for index in seeds_for_owner:
            owners[index] = owner
            distance[index] = 0.0
            queue.append((0.0, index))
    heapq.heapify(queue)
    while queue:
        length, index = heapq.heappop(queue)
        if length != distance[index]:
            continue
        for neighbor, weight in graph[index]:
            candidate = length + weight
            if candidate < distance[neighbor]:
                distance[neighbor] = candidate
                owners[neighbor] = owners[index]
                heapq.heappush(queue, (candidate, neighbor))

    profiles = []
    owners = np.array(owners)
    for owner in range(len(seeds)):
        members = np.flatnonzero(owners == owner)
        local = {index: i for i, index in enumerate(members)}
        neighbors = [[(local[j], d) for j, d in graph[index] if j in local] for index in members]
        try:
            points, _, sections = _extract_curve(coords[members], neighbors)
        except ValueError:
            return []
        profiles.append(_surface_profile(points, sections))
    return profiles


def _shell_data(faces):
    vertices = sorted({vertex for face in faces for vertex in face.verts}, key=lambda vertex: vertex.index)
    vertex_ids = {vertex: index for index, vertex in enumerate(vertices)}
    coords = np.array([vertex.co[:] for vertex in vertices])
    graph = [
        [(vertex_ids[neighbor], edge.calc_length()) for edge in vertex.link_edges
         if edge.link_faces and (neighbor := edge.other_vert(vertex)) in vertex_ids]
        for vertex in vertices
    ]
    triangles = [[vertex_ids[vertex] for vertex in face.verts] for face in faces]
    tree = BVHTree.FromPolygons(coords.tolist(), triangles, all_triangles=True)
    points, widths, sections = _extract_curve(coords, graph)
    profiles = _tip_branches(coords, graph) or [_surface_profile(points, sections)]
    return points, widths, tree, profiles


def blocked_rays(tree, rays):
    blocked = []
    for ray in rays:
        start, end = Vector(ray["start"]), Vector(ray["end"])
        direction = end - start
        if not all(math.isfinite(value) for value in (*start, *end)) or direction.length <= 1e-7:
            raise ValueError(f"Invalid gap ray {ray['id']}")
        if tree.ray_cast(start, direction.normalized(), direction.length)[0] is not None:
            blocked.append(ray["id"])
    return blocked


def _gap_probes(shells, source_tree):
    # Test a few close neighbors for each shell. Candidate segments must lie
    # between actual hits on the two source shells and clear the entire source.
    neighbors = [[] for _ in shells]
    for a, (points, _, _, _) in enumerate(shells):
        for b in range(a + 1, len(shells)):
            delta = points[1:-1, None, :] - shells[b][0][None, 1:-1, :]
            distances = np.sum(delta * delta, axis=2)
            distance = float(distances.min())
            for index in (a, b):
                neighbors[index].append((distance, (a, b)))
                neighbors[index].sort()
                del neighbors[index][4:]
    targets = set()
    rays = []
    for choices in neighbors:
        targets.update(pair for _, pair in choices)
    for a, b in sorted(targets):
        points_a, _, tree_a, _ = shells[a]
        points_b, _, tree_b, _ = shells[b]
        delta = points_a[1:-1, None, :] - points_b[None, 1:-1, :]
        distances = np.sum(delta * delta, axis=2)
        for flat_index in np.argsort(distances, axis=None, kind="stable"):
            i, j = np.unravel_index(flat_index, distances.shape)
            p, q = Vector(points_a[i + 1]), Vector(points_b[j + 1])
            delta = q - p
            span = delta.length
            if span < 0.001:
                continue
            unit = delta.normalized()
            _, _, ia, first = tree_a.ray_cast(p, unit, span)
            _, _, ib, last = tree_b.ray_cast(q, -unit, span)
            if ia is None or ib is None or span - first - last <= 0.0004:
                continue
            pad = 0.15 * (span - first - last)
            start, end = p + unit * (first + pad), q - unit * (last + pad)
            ray = {"id": f"shell-{a:03d}-{b:03d}", "shells": [a, b], "start": list(start), "end": list(end)}
            if not blocked_rays(source_tree, [ray]):
                rays.append(ray)
                break
    return rays


def extract_hair_shells(objects, declared_rays=()):
    with welded_surface(objects) as (bm, components):
        if not components:
            raise ValueError("Input has no mesh shells")
        shells = []
        for i, faces in enumerate(components):
            try:
                shells.append(_shell_data(faces))
            except ValueError as exc:
                raise ValueError(f"Cannot recover source shell {i}: {exc}") from exc
        source_tree = BVHTree.FromBMesh(bm)
        if blocked := blocked_rays(source_tree, declared_rays):
            raise ValueError(f"Declared gap rays are already blocked in the source: {blocked}")
        rays = _gap_probes(shells, source_tree) + list(declared_rays)
        if len(shells) > 1 and not rays:
            raise ValueError("No open gap could be verified between source shells")
        source = {
            "shells": len(shells),
            "triangles": len(bm.faces),
            "non_manifold_edges": sum(len(edge.link_faces) > 2 for edge in bm.edges),
        }
    return [(points, widths, profile) for points, widths, _, profile in shells], rays, source


def _audit_strand_ids(objects, components, expected_sources):
    positions = KDTree(sum(len(obj.data.vertices) for obj in objects))
    strand_ids = []
    for obj in objects:
        strands = obj.data.attributes.get("_STRAND_ID")
        sources = obj.data.attributes.get("_SOURCE_SHELL")
        if strands is None or sources is None or strands.domain != "POINT" or sources.domain != "POINT":
            return {"valid": False, "reason": "missing_strand_attributes"}
        matrix = obj.matrix_world
        for vertex, strand, source in zip(obj.data.vertices, strands.data, sources.data):
            value = strand.value
            if not (0 <= value < len(expected_sources) and value == int(value)
                    and source.value == expected_sources[int(value)]):
                return {"valid": False, "reason": "unexpected_source_strand_mapping"}
            positions.insert(matrix @ vertex.co, len(strand_ids))
            strand_ids.append(int(value))
    positions.balance()
    claimed = set()
    for component in components:
        labels = set()
        for vertex in {vertex for face in component for vertex in face.verts}:
            _, index, distance = positions.find(vertex.co)
            if index is None or distance > 1e-4:
                return {"valid": False, "reason": "unmapped_welded_vertex"}
            labels.add(strand_ids[index])
        if len(labels) != 1 or claimed & labels:
            return {"valid": False, "reason": "merged_or_split_source_strand"}
        claimed.update(labels)
    return {"valid": len(claimed) == len(expected_sources), "strands": len(claimed),
            "source_groups": len({expected_sources[index] for index in claimed})}


def audit_rebuilt_shells(objects, rays, expected_sources=None):
    with welded_surface(objects) as (bm, components):
        audit = {
            "shells": len(components),
            "non_manifold_edges": sum(not edge.is_manifold for edge in bm.edges),
            "blocked_gap_rays": blocked_rays(BVHTree.FromBMesh(bm), rays),
        }
        if expected_sources is not None:
            audit["provenance"] = _audit_strand_ids(objects, components, expected_sources)
        return audit


def separate_weld_contacts(bm, shell_layer):
    """Keep coincident vertices of different strands apart at the QA weld tolerance."""
    vertices = list(bm.verts)
    shell_ids = [vertex[shell_layer] for vertex in vertices]
    clearance = 0.00012
    for _ in range(6):
        tree = KDTree(len(vertices))
        for i, vertex in enumerate(vertices):
            tree.insert(vertex.co, i)
        tree.balance()
        displacement = {}
        for i, vertex in enumerate(vertices):
            for point, j, distance in tree.find_range(vertex.co, clearance):
                if j <= i or shell_ids[i] == shell_ids[j]:
                    continue
                direction = (vertex.co - point).normalized() if distance > 1e-10 else Vector((1, 0, 0))
                move = direction * ((clearance + 0.00001 - distance) * 0.5)
                displacement[i] = displacement.get(i, Vector()) + move
                displacement[j] = displacement.get(j, Vector()) - move
        if not displacement:
            break
        for index, move in displacement.items():
            vertices[index].co += move


def _nearest_gap_segments(points, starts, directions):
    """Find the nearest ray segment to each polyline edge, with bounded endpoints."""
    starts = starts[None, :, :]
    rays = directions[None, :, :]
    edges = np.diff(points, axis=0)[:, None, :]
    delta = points[:-1, None, :] - starts
    aa = np.maximum(np.sum(edges * edges, axis=2), 1e-20)
    bb = np.sum(edges * rays, axis=2)
    cc = np.sum(rays * rays, axis=2)
    dd = np.sum(edges * delta, axis=2)
    ee = np.sum(rays * delta, axis=2)
    denom = aa * cc - bb * bb
    interior = denom > 1e-24
    s = np.divide(bb * ee - cc * dd, denom, out=np.zeros_like(denom), where=interior)
    t = np.divide(aa * ee - bb * dd, denom, out=np.zeros_like(denom), where=interior)
    interior &= (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)
    dists = np.full_like(denom, np.inf)
    gap = np.zeros_like(delta)
    for ss, tt, valid in [
        (s, t, interior),
        (0, np.clip(ee / cc, 0, 1), True),
        (1, np.clip((ee + bb) / cc, 0, 1), True),
        (np.clip(-dd / aa, 0, 1), 0, True),
        (np.clip((bb - dd) / aa, 0, 1), 1, True),
    ]:
        difference = delta + np.asarray(ss)[..., None] * edges - np.asarray(tt)[..., None] * rays
        distance = np.sum(difference * difference, axis=2)
        better = valid & (distance < dists)
        dists[better] = distance[better]
        gap[better] = difference[better]
    nearest = np.argmin(dists, axis=1)
    rows = np.arange(len(points) - 1)
    return np.sqrt(dists[rows, nearest]), gap[rows, nearest], directions[nearest]


def fit_gap_clearance(points, widths, rays, minimum_width, *, cap_width=True):
    """Keep rings outside measured free-space segments, using the smallest local edits."""
    if not rays:
        return points, widths
    starts = np.asarray([ray["start"] for ray in rays])
    directions = np.asarray([ray["end"] for ray in rays]) - starts
    adjusted = points.copy()
    padding = 0.00018
    profile_radius = 0.55
    clearance = minimum_width * profile_radius + padding
    for _ in range(24):
        distances, offsets, near_directions = _nearest_gap_segments(adjusted, starts, directions)
        mask = distances < clearance
        if not mask.any():
            break
        missing_direction = mask & (distances < 1e-9)
        offsets[missing_direction] = np.cross(np.diff(adjusted, axis=0), near_directions)[missing_direction]
        norm = np.maximum(np.linalg.norm(offsets, axis=1), 1e-20)
        push = offsets / norm[:, None] * np.maximum(clearance + 0.00006 - distances, 0)[:, None]
        displacement = np.zeros_like(adjusted)
        displacement[:-1] += push
        displacement[1:] += push
        adjusted += displacement * 0.65
    if not cap_width:
        return adjusted, widths
    distances, _, _ = _nearest_gap_segments(adjusted, starts, directions)
    allowed = (distances - padding) / profile_radius
    widths = widths.copy()
    widths[:-1] = np.minimum(widths[:-1], allowed)
    widths[1:] = np.minimum(widths[1:], allowed)
    return adjusted, np.maximum(widths, minimum_width)
