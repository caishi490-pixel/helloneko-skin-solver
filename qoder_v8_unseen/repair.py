import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np


def editable_region(faces, patch, seeds):
    adjacent = faces[np.isin(faces, seeds).any(axis=1)].ravel()
    return np.intersect1d(np.union1d(seeds, adjacent), patch)


def set_pair_fraction(weights, region, upper, lower, fractions):
    changed = weights.copy()
    pair_total = changed[region, upper] + changed[region, lower]
    changed[region, upper] = pair_total * (1.0 - fractions)
    changed[region, lower] = pair_total * fractions
    return changed


def load_danica(work_dir):
    work_dir = Path(work_dir)
    spec = importlib.util.spec_from_file_location("danica_source", work_dir / "source.py")
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    asset = source.load()
    samples = np.load(work_dir / "samples.npz")
    p = samples["P"]
    focus = samples["focus"]
    tri = p[samples["F"][focus]]
    edge1, edge2 = np.triu_indices(len(focus), 1)
    distances = np.linalg.norm(
        tri[edge1][:, :, None] - tri[edge2][:, None, :], axis=-1,
    )
    keep = distances.min(axis=(1, 2)) >= 1e-5
    influences = []
    for bone in range(133, 162):
        vertices, slots = np.where(asset.I == bone)
        if len(vertices):
            influences.append((bone, vertices, slots))
    return SimpleNamespace(
        P=p,
        F=samples["F"],
        I=asset.I,
        W=asset.W,
        bones=asset.bones,
        ax=samples["ax"],
        tw=samples["tw"],
        elbow=samples["elbow"],
        guide=samples["guide"],
        focus=focus,
        patch=samples["patch"],
        pair_i=edge1[keep],
        pair_j=edge2[keep],
        influences=influences,
        sha256=asset.sha,
    )


def axis_rotation(axis, degrees):
    angle = np.deg2rad(degrees)
    cross = np.array([
        [0, -axis[2], axis[1]],
        [axis[2], 0, -axis[0]],
        [-axis[1], axis[0], 0],
    ])
    return np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * (cross @ cross)


def bone_transform(point, axis, degrees):
    matrix = np.eye(4)
    matrix[:3, :3] = axis_rotation(axis, degrees)
    matrix[:3, 3] = point - matrix[:3, :3] @ point
    return matrix


def bone_point(data, bone):
    return np.asarray(data.bones[bone]["pos"])[[0, 2, 1]]


def pose_matrices(data, flex, twist):
    matrices = np.tile(np.eye(4), (len(data.bones), 1, 1))
    bend = bone_transform(data.elbow, data.ax, flex)
    turn = bone_transform(bone_point(data, 134), data.tw, twist)
    matrices[133] = bend
    matrices[134] = bend @ turn
    for bone in (135, 136, 137):
        ratio = data.bones[bone]["add"][1]
        matrices[bone] = bend @ bone_transform(
            bone_point(data, bone), data.tw, twist * ratio,
        )
    for bone in range(138, 161):
        matrices[bone] = bend @ turn
    matrices[161] = bone_transform(data.guide, data.ax, 0.5 * flex)
    return matrices


def skin(data, weights, flex, twist):
    matrices = pose_matrices(data, flex, twist)
    vertices = data.P.copy()
    for bone, ids, slots in data.influences:
        transform = matrices[bone]
        vertices[ids] += weights[ids, slots, None] * (
            data.P[ids] @ (transform[:3, :3] - np.eye(3)).T + transform[:3, 3]
        )
    return vertices


def segments_cross_triangles(source, destination):
    u = destination[:, 1] - destination[:, 0]
    v = destination[:, 2] - destination[:, 0]
    normals = np.cross(u, v)
    crossed = np.zeros(len(source), dtype=bool)
    for corner in range(3):
        point = source[:, corner]
        direction = source[:, (corner + 1) % 3] - point
        denominator = (normals * direction).sum(axis=1)
        safe = np.abs(denominator) > 1e-12
        distance = (normals * (destination[:, 0] - point)).sum(axis=1) / np.where(
            safe, denominator, 1.0,
        )
        hit = point + distance[:, None] * direction
        inside = safe & (distance > 1e-7) & (distance < 1 - 1e-7)
        for edge in range(3):
            start = destination[:, edge]
            cross = np.cross(destination[:, (edge + 1) % 3] - start, hit - start)
            inside &= (cross * normals).sum(axis=1) > 1e-7 * (normals * normals).sum(axis=1)
        crossed |= inside
    return crossed


def candidate_weights(data, region, fractions):
    changed = data.W.copy()
    pair = np.column_stack((bone_weight(data, 129)[region], bone_weight(data, 133)[region]))
    allocation = set_pair_fraction(
        pair, np.arange(len(region)), upper=0, lower=1, fractions=fractions,
    )
    for row, vertex in enumerate(region):
        for column, bone in ((0, 129), (1, 133)):
            slots = np.flatnonzero(data.I[vertex] == bone)
            if len(slots):
                changed[vertex, slots[0]] = allocation[row, column]
            elif abs(allocation[row, column]) > 1e-12:
                raise ValueError(f"Vertex {vertex} has no slot for bone {bone}")
    return changed


def pair_candidate_skin(data, region, fractions, flex, twist):
    vertices = skin(data, data.W, flex, twist)
    pair = np.column_stack((bone_weight(data, 129)[region], bone_weight(data, 133)[region]))
    changed = set_pair_fraction(
        pair, np.arange(len(region)), upper=0, lower=1, fractions=fractions,
    )
    lower_delta = changed[:, 1] - pair[:, 1]
    bend = pose_matrices(data, flex, twist)[133]
    bent = data.P[region] @ bend[:3, :3].T + bend[:3, 3]
    vertices[region] += lower_delta[:, None] * (bent - data.P[region])
    return vertices


def bone_weight(data, bone):
    return (data.W * (data.I == bone)).sum(axis=1)


def local_collision_pairs(data, vertices):
    triangles = vertices[data.F[data.focus]]
    minimum = triangles.min(axis=1)
    maximum = triangles.max(axis=1)
    i, j = data.pair_i, data.pair_j
    possible = np.all(
        (minimum[i] <= maximum[j]) & (minimum[j] <= maximum[i]), axis=1,
    )
    left, right = i[possible], j[possible]
    crossed = segments_cross_triangles(
        triangles[left], triangles[right],
    ) | segments_cross_triangles(triangles[right], triangles[left])
    return sorted(zip(
        data.focus[left[crossed]].tolist(),
        data.focus[right[crossed]].tolist(),
    ))


def deformation_metrics(data, vertices):
    if not hasattr(data, "metric_context"):
        triangles = data.P[data.F[data.focus]]
        edge1 = triangles[:, 1] - triangles[:, 0]
        edge2 = triangles[:, 2] - triangles[:, 0]
        rest_d = np.stack((edge1, edge2), axis=-1)
        rest_normals = np.cross(edge1, edge2)
        rest_area = np.linalg.norm(rest_normals, axis=1)
        rest_normals /= np.maximum(rest_area[:, None], 1e-12)
        inverse = np.linalg.inv(
            np.linalg.cholesky(rest_d.transpose(0, 2, 1) @ rest_d).transpose(0, 2, 1),
        )
        edges = {}
        for index, triangle in enumerate(data.F[data.focus]):
            for corner in range(3):
                edge = tuple(sorted((triangle[corner], triangle[(corner + 1) % 3])))
                edges.setdefault(edge, []).append(index)
        edge_a, edge_b = np.array([value for value in edges.values() if len(value) == 2]).T
        dot = np.clip((rest_normals[edge_a] * rest_normals[edge_b]).sum(axis=1), -1, 1)
        data.metric_context = inverse, rest_area, edge_a, edge_b, np.degrees(np.arccos(dot))

    inverse, rest_area, edge_a, edge_b, rest_angles = data.metric_context
    triangles = vertices[data.F[data.focus]]
    edge1 = triangles[:, 1] - triangles[:, 0]
    edge2 = triangles[:, 2] - triangles[:, 0]
    local_d = np.stack((edge1, edge2), axis=-1)
    cross = np.cross(edge1, edge2)
    area = np.linalg.norm(cross, axis=1)
    normals = cross / np.maximum(area[:, None], 1e-12)
    singular = np.linalg.svd(local_d @ inverse, compute_uv=False)
    relative_area = area / rest_area
    strain = np.max(np.abs(singular - 1), axis=1)
    dot = np.clip((normals[edge_a] * normals[edge_b]).sum(axis=1), -1, 1)
    angle_change = np.abs(np.degrees(np.arccos(dot)) - rest_angles)
    severe = angle_change > 60
    risky = (singular[:, 0] > 2) | (singular[:, 1] < 0.4) | (relative_area < 0.1)
    risky[edge_a[severe]] = True
    risky[edge_b[severe]] = True
    return {
        "min_area": float(relative_area.min()),
        "min_stretch": float(singular[:, 1].min()),
        "max_stretch": float(singular[:, 0].max()),
        "p95_strain": float(np.quantile(strain, 0.95)),
        "max_angle_change": float(angle_change.max()),
        "angle_p90": float(np.quantile(angle_change, 0.9)),
        "angle_p95": float(np.quantile(angle_change, 0.95)),
        "angle_mean": float(angle_change.mean()),
        "sharp_edges": int((angle_change > 20).sum()),
        "marked": int(risky.sum()),
    }


def quality_regression(reference, candidate):
    return {
        "area": max(0.0, reference["min_area"] - candidate["min_area"]),
        "compression": max(0.0, reference["min_stretch"] - candidate["min_stretch"]),
        "stretch": max(0.0, candidate["max_stretch"] - reference["max_stretch"]),
        "angle": max(0.0, candidate["max_angle_change"] - reference["max_angle_change"]),
        "marked": max(0, candidate["marked"] - reference["marked"]),
    }


def fraction_smoothness(data, region, fractions):
    pair = bone_weight(data, 129) + bone_weight(data, 133)
    lower = bone_weight(data, 133)
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    current = original.copy()
    current[region] = fractions
    edges = set()
    for triangle in data.F[np.isin(data.F, region).any(axis=1)]:
        for corner in range(3):
            edges.add(tuple(sorted((triangle[corner], triangle[(corner + 1) % 3]))))
    edge_a, edge_b = np.array(sorted(edges)).T
    incident = np.isin(edge_a, region) | np.isin(edge_b, region)
    valid = incident & (pair[edge_a] > 1e-10) & (pair[edge_b] > 1e-10)
    if not valid.any():
        return 0.0
    delta = current[edge_a[valid]] - current[edge_b[valid]]
    return float(np.mean(delta * delta))


def evaluate_pair_quality(data, region, poses, fractions):
    quality = {key: 0.0 for key in ("area", "compression", "stretch", "angle", "marked")}
    quality_cost = 0.0
    structural_cost = 0.0
    structural_cases = 0
    fold_cost = 0.0
    fold_absolute = 0.0
    geometry_cost = 0.0
    counts = []
    metrics = []
    references = []
    for flex, twist in poses:
        baseline = skin(data, data.W, flex, twist)
        reference = deformation_metrics(data, baseline)
        vertices = pair_candidate_skin(data, region, fractions, flex, twist)
        current = deformation_metrics(data, vertices)
        displacement = vertices[region] - baseline[region]
        geometry_cost += float(np.mean((displacement * displacement).sum(axis=1)))
        for key in ("angle_p95", "angle_mean", "angle_p90"):
            scale = max(reference[key], 5.0 if key != "angle_mean" else 1.0)
            fold_cost += max(0.0, current[key] - reference[key]) / scale
        fold_cost += max(0, current["sharp_edges"] - reference["sharp_edges"]) * 0.05
        fold_absolute += (
            current["angle_p95"] / 50
            + current["angle_mean"] / 50
            + current["sharp_edges"] / 100
        )
        regression = quality_regression(reference, current)
        for key in quality:
            quality[key] += regression[key]
        structural = (
            regression["area"] / max(reference["min_area"], 0.05)
            + regression["compression"] / max(reference["min_stretch"], 0.05)
            + regression["stretch"] / max(reference["max_stretch"], 1.0)
            + regression["angle"] / 180.0
        )
        structural_cost += structural
        quality_cost += structural + regression["marked"]
        structural_cases += int(any(
            regression[key] > (0.005 if key == "angle" else 1e-6)
            for key in ("area", "compression", "stretch", "angle")
        ))
        counts.append(len(local_collision_pairs(data, vertices)))
        references.append(reference)
        metrics.append(current)
    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    delta = pair * (fractions - original)
    return SimpleNamespace(
        score=sum(counts),
        counts=counts,
        penalty=float(np.mean(delta * delta)),
        quality=quality,
        quality_cost=float(quality_cost),
        structural_cost=float(structural_cost),
        structural_cases=structural_cases,
        fold_cost=float(fold_cost),
        fold_absolute=float(fold_absolute),
        geometry_cost=float(geometry_cost),
        smoothness=fraction_smoothness(data, region, fractions),
        metrics=metrics,
        references=references,
    )


def quality_objective(result):
    return (
        result.score * 1e9
        + result.structural_cases * 1e6
        + result.structural_cost * 1e4
        + result.quality["marked"] * 100
        + result.smoothness
        + result.penalty
    )


def coordinate_polish_quality(
    data, region, poses, initial_fractions, sweeps=1, steps=10,
):
    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    has_slots = (data.I[region] == 129).any(axis=1) & (data.I[region] == 133).any(axis=1)
    active = (pair > 1e-10) & has_slots
    fractions = np.clip(np.asarray(initial_fractions).copy(), 0, 1)
    fractions[~active] = original[~active]
    best = evaluate_pair_quality(data, region, poses, fractions)
    best.fractions = fractions
    best.objective = quality_objective(best)
    evaluations = 1

    for _ in range(sweeps):
        for index in np.flatnonzero(active):
            for value in np.linspace(0, 1, steps + 1):
                candidate = best.fractions.copy()
                candidate[index] = value
                result = evaluate_pair_quality(data, region, poses, candidate)
                result.fractions = candidate
                result.objective = quality_objective(result)
                evaluations += 1
                if result.objective < best.objective:
                    best = result

    best.active = active
    best.evaluations = evaluations
    return best


def fold_objective(result):
    return (
        result.score * 1e12
        + result.structural_cases * 1e9
        + result.quality["marked"] * 1e7
        + result.structural_cost * 1e6
        + result.fold_cost * 1e4
        + result.fold_absolute * 100
        + result.geometry_cost * 1e5
        + result.smoothness
        + result.penalty
    )


def coordinate_polish_fold(
    data, region, poses, initial_fractions, sweeps=1, steps=10,
):
    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    has_slots = (data.I[region] == 129).any(axis=1) & (data.I[region] == 133).any(axis=1)
    active = (pair > 1e-10) & has_slots
    fractions = np.clip(np.asarray(initial_fractions).copy(), 0, 1)
    fractions[~active] = original[~active]
    best = evaluate_pair_quality(data, region, poses, fractions)
    best.fractions = fractions
    best.objective = fold_objective(best)
    evaluations = 1

    for _ in range(sweeps):
        for index in np.flatnonzero(active):
            for value in np.linspace(0, 1, steps + 1):
                candidate = best.fractions.copy()
                candidate[index] = value
                result = evaluate_pair_quality(data, region, poses, candidate)
                result.fractions = candidate
                result.objective = fold_objective(result)
                evaluations += 1
                if result.objective < best.objective:
                    best = result

    best.active = active
    best.evaluations = evaluations
    return best


def optimize_pair_quality(
    data, region, poses, seed=20261221, iterations=2500, initial_fractions=None,
):
    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(lower, pair, out=np.zeros_like(pair), where=pair > 1e-10)
    has_slots = (data.I[region] == 129).any(axis=1) & (data.I[region] == 133).any(axis=1)
    active = (pair > 1e-10) & has_slots
    best = None
    evaluations = 0

    def consider(candidate):
        nonlocal best, evaluations
        candidate = np.clip(candidate, 0, 1)
        candidate[~active] = original[~active]
        result = evaluate_pair_quality(data, region, poses, candidate)
        result.objective = quality_objective(result)
        result.fractions = candidate.copy()
        evaluations += 1
        if best is None or (result.objective, result.penalty) < (best.objective, best.penalty):
            best = result

    consider(original)
    if initial_fractions is not None:
        consider(np.asarray(initial_fractions).copy())
    for offset in np.linspace(-0.6, 0.6, 25):
        consider(original + offset)

    rng = np.random.default_rng(seed)
    exploration = min(500, max(1, iterations // 5))
    for iteration in range(iterations):
        if iteration < exploration:
            candidate = original + rng.uniform(-0.5, 0.5, len(region))
        else:
            scale = 0.12 if iteration < iterations * 0.6 else 0.05
            candidate = best.fractions + rng.normal(0, scale, len(region))
        consider(candidate)

    best.active = active
    best.evaluations = evaluations
    return best


def optimize_pair(data, region, poses, seed=20261221, iterations=2500):
    pair = bone_weight(data, 129)[region] + bone_weight(data, 133)[region]
    lower = bone_weight(data, 133)[region]
    original = np.divide(
        lower, pair, out=np.zeros_like(pair), where=pair > 1e-10,
    )
    has_slots = (data.I[region] == 129).any(axis=1) & (data.I[region] == 133).any(axis=1)
    active = (pair > 1e-10) & has_slots
    rest = data.P[region]
    contexts = []
    for flex, twist in poses:
        baseline = skin(data, data.W, flex, twist)
        bend = pose_matrices(data, flex, 0)[133]
        bent = rest @ bend[:3, :3].T + bend[:3, 3]
        contexts.append((baseline, bent - rest))

    def evaluate(delta):
        counts = []
        for baseline, bent_delta in contexts:
            vertices = baseline.copy()
            vertices[region] += delta[:, None] * bent_delta
            counts.append(len(local_collision_pairs(data, vertices)))
        return sum(counts), counts

    best_score = np.iinfo(np.int64).max
    best_penalty = float("inf")
    best_delta = np.zeros(len(region))
    best_counts = []
    for offset in np.linspace(-0.6, 0.6, 25):
        fractions = np.clip(original + offset, 0, 1)
        fractions[~active] = original[~active]
        delta = pair * (fractions - original)
        score, counts = evaluate(delta)
        penalty = float(np.mean(delta * delta))
        if (score, penalty) < (best_score, best_penalty):
            best_score, best_penalty = score, penalty
            best_delta, best_counts = delta, counts

    rng = np.random.default_rng(seed)
    for iteration in range(iterations):
        if iteration < 500:
            fractions = np.clip(original + rng.uniform(-0.5, 0.5, len(region)), 0, 1)
        else:
            scale = 0.12 if iteration < 1500 else 0.05
            fractions = np.clip(
                original + best_delta / np.maximum(pair, 1e-10)
                + rng.normal(0, scale, len(region)),
                0, 1,
            )
        fractions[~active] = original[~active]
        delta = pair * (fractions - original)
        score, counts = evaluate(delta)
        penalty = float(np.mean(delta * delta))
        if (score, penalty) < (best_score, best_penalty):
            best_score, best_penalty = score, penalty
            best_delta, best_counts = delta, counts

    fractions = np.clip(original + best_delta / np.maximum(pair, 1e-10), 0, 1)
    fractions[~active] = original[~active]
    return SimpleNamespace(
        fractions=fractions,
        score=best_score,
        counts=best_counts,
        penalty=best_penalty,
        active=active,
        evaluations=25 + iterations,
    )
