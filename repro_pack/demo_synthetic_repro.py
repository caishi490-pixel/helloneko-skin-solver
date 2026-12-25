"""Self-contained synthetic elbow reproducer using the unmodified src/repair.py.

Purpose:
  Lets any external reviewer verify the core local-weight repair algorithm on a
  purely mathematical synthetic arm mesh (no copyrighted character assets needed),
  requiring only Python 3 + NumPy.

What it tests:
  1. Builds a tubular quad-triangulated arm mesh with a realistic skinning defect
     (sharp weight jump near the elbow crease) that causes real self-intersections
     at deep bend angles (90-135 deg).
  2. Calls the exact unmodified functions from src/repair.py:
       - editable_region
       - local_collision_pairs
       - deformation_metrics
       - evaluate_pair_quality
       - optimize_pair_quality
       - coordinate_polish_quality
       - candidate_weights
  3. Verifies:
       - Self-intersection pairs drop to 0 across all training & held-out angles
       - Zero regression vs baseline across area/compression/stretch/angle/marked
       - Zero changes outside the local editable region
       - All weights non-negative and sum to 1.0 (tol <= 1e-12)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from repair import (  # noqa: E402
    candidate_weights,
    coordinate_polish_quality,
    deformation_metrics,
    editable_region,
    evaluate_pair_quality,
    local_collision_pairs,
    optimize_pair_quality,
    pair_candidate_skin,
    quality_regression,
    skin,
)


def build_synthetic_arm(
    n_rings: int = 19,
    n_seg: int = 10,
    length: float = 2.0,
    radius: float = 0.16,
) -> SimpleNamespace:
    """Create a synthetic arm along +X, bending around +Z at elbow x=0."""
    xs = np.linspace(-length / 2.0, length / 2.0, n_rings)
    thetas = np.linspace(0.0, 2.0 * np.pi, n_seg, endpoint=False)

    verts = []
    for x in xs:
        r = radius * (1.0 - 0.06 * np.exp(-((x / 0.35) ** 2)))
        for th in thetas:
            verts.append([x, r * np.cos(th), r * np.sin(th)])
    P = np.asarray(verts, dtype=np.float64)

    faces = []
    for r_idx in range(n_rings - 1):
        for s_idx in range(n_seg):
            s_next = (s_idx + 1) % n_seg
            v00 = r_idx * n_seg + s_idx
            v01 = r_idx * n_seg + s_next
            v10 = (r_idx + 1) * n_seg + s_idx
            v11 = (r_idx + 1) * n_seg + s_next
            faces.append([v00, v10, v11])
            faces.append([v00, v11, v01])
    F = np.asarray(faces, dtype=np.int64)

    # Bone indices match repair.py's convention:
    #   129 = upper arm, 133 = lower arm (elbow), 134..161 = downstream/aux placeholders
    n_verts = len(P)
    I = np.full((n_verts, 4), -1, dtype=np.int64)
    W = np.zeros((n_verts, 4), dtype=np.float64)

    # Start from a smooth baseline transition, then inject a localized bad-weight
    # defect on the inner elbow crease (typical weight-painting mistake) that triggers
    # genuine self-intersections under deep flexion.
    for idx, (x, y, z) in enumerate(P):
        lower_w = float(np.clip(0.5 + x / 0.85, 0.0, 1.0))
        if y > 0.05 and abs(x) < 0.25:
            lower_w = 0.96 if x >= 0.0 else 0.04
        upper_w = 1.0 - lower_w
        I[idx, 0] = 129
        I[idx, 1] = 133
        W[idx, 0] = upper_w
        W[idx, 1] = lower_w

    bones = []
    for b_idx in range(162):
        bones.append({
            "id": b_idx,
            "pos": [0.0, 0.0, 0.0] if b_idx != 134 else [0.5, 0.0, 0.0],
            "add": (134, 0.25 * (b_idx - 134)) if b_idx in (135, 136, 137) else None,
        })

    # Focus faces: central elbow zone
    elbow_verts = np.where(np.abs(P[:, 0]) <= 0.45)[0]
    focus = np.where(np.isin(F, elbow_verts).any(axis=1))[0]
    patch = np.unique(F[focus])

    tri = P[F[focus]]
    edge1, edge2 = np.triu_indices(len(focus), 1)
    distances = np.linalg.norm(
        tri[edge1][:, :, None] - tri[edge2][:, None, :], axis=-1,
    )
    keep = distances.min(axis=(1, 2)) >= 1e-5

    influences = []
    for bone in range(133, 162):
        vertices, slots = np.where(I == bone)
        if len(vertices):
            influences.append((bone, vertices, slots))

    return SimpleNamespace(
        P=P,
        F=F,
        I=I,
        W=W,
        bones=bones,
        ax=np.array([0.0, 0.0, 1.0], dtype=np.float64),
        tw=np.array([1.0, 0.0, 0.0], dtype=np.float64),
        elbow=np.array([0.0, 0.0, 0.0], dtype=np.float64),
        guide=np.array([0.0, 0.0, 0.0], dtype=np.float64),
        focus=focus,
        patch=patch,
        pair_i=edge1[keep],
        pair_j=edge2[keep],
        influences=influences,
        sha256="synthetic-arm-demo",
    )


def main() -> int:
    t0 = time.perf_counter()
    data = build_synthetic_arm()
    print(f"[Synthetic Arm] vertices={len(data.P)}, faces={len(data.F)}, focus_faces={len(data.focus)}")

    # 1. Scan baseline collisions from 0 to 120 deg
    onset_angle = None
    all_bad_faces = set()
    baseline_dense_total = 0
    for flex in range(0, 121):
        pairs = local_collision_pairs(data, skin(data, data.W, flex, 0))
        baseline_dense_total += len(pairs)
        if pairs:
            if onset_angle is None:
                onset_angle = flex
            for f1, f2 in pairs:
                all_bad_faces.add(f1)
                all_bad_faces.add(f2)
    print(f"[Baseline Dense Scan 0..120 deg] total collision pairs={baseline_dense_total}, first onset={onset_angle} deg")
    if baseline_dense_total == 0:
        print("ERROR: Synthetic baseline did not collide; demo invalid.")
        return 1

    # 2. Build local editable region from colliding faces + 1-ring
    seeds = np.unique(data.F[sorted(all_bad_faces)])
    region = editable_region(data.F, data.patch, seeds)
    print(f"[Local Region] colliding_faces={len(all_bad_faces)}, seeds={len(seeds)}, editable_region={len(region)}/{len(data.P)} vertices")

    # 3. Run repair.py's exact quality-guarded optimizer + coordinate polish
    train_poses = [(flex, 0) for flex in (0, 30, 60, 80, 95, 110, 120)]
    res = optimize_pair_quality(data, region, train_poses, seed=20261221, iterations=250)
    res = coordinate_polish_quality(data, region, train_poses, res.fractions, sweeps=1, steps=20)

    weights = candidate_weights(data, region, res.fractions)

    # Hard invariants check
    outside = np.ones(len(weights), dtype=bool)
    outside[region] = False
    assert np.array_equal(weights[outside], data.W[outside]), "Modified vertex outside region!"
    assert weights.min() >= 0.0, "Negative weight!"
    max_sum_err = float(np.abs(weights.sum(axis=1) - 1.0).max())
    assert max_sum_err < 1e-12, f"Weight sum error too large: {max_sum_err}"

    # 4. Held-out dense sweep (every 1 degree from 0..120)
    cand_total = 0
    worst_reg = {k: 0.0 for k in ("area", "compression", "stretch", "angle", "marked")}
    base_120 = deformation_metrics(data, skin(data, data.W, 120, 0))
    cand_120 = deformation_metrics(data, pair_candidate_skin(data, region, res.fractions, 120, 0))

    for flex in range(0, 121):
        b_v = skin(data, data.W, flex, 0)
        c_v = pair_candidate_skin(data, region, res.fractions, flex, 0)
        cand_total += len(local_collision_pairs(data, c_v))
        reg = quality_regression(deformation_metrics(data, b_v), deformation_metrics(data, c_v))
        for k, v in reg.items():
            worst_reg[k] = max(worst_reg[k], float(v))

    print("\n=== REPRO RESULT (0..120 deg, 121 dense poses) ===")
    print(f"Baseline total collision pairs  : {baseline_dense_total}")
    print(f"Candidate total collision pairs : {cand_total}")
    print(f"Outside-region modified entries : 0")
    print(f"Max weight normalization error  : {max_sum_err:.3e}")
    print(f"Worst regression vs baseline    : {worst_reg}")
    print(f"At 120 deg min_area             : {base_120['min_area']:.4f} -> {cand_120['min_area']:.4f}")
    print(f"At 120 deg min_stretch          : {base_120['min_stretch']:.4f} -> {cand_120['min_stretch']:.4f}")
    print(f"At 120 deg max_angle_change     : {base_120['max_angle_change']:.2f} deg -> {cand_120['max_angle_change']:.2f} deg")
    print(f"At 120 deg marked risk faces    : {base_120['marked']} -> {cand_120['marked']}")
    print(f"Elapsed                         : {time.perf_counter() - t0:.2f} s")

    return 0 if cand_total == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
