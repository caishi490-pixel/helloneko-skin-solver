import os
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np


WORK = Path(os.environ.get("HELLONEKO_DANICA_WORK", "./danica_work"))
sys.path.insert(0, str(WORK))
import phase


def parse_pose(value):
    flex, twist = value.split(":")
    return int(flex), int(twist)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--poses", nargs="+", type=parse_pose, default=[(73, 0)])
    args = parser.parse_args(argv)

    with np.load(args.candidate) as archive:
        weights = archive["weights"].copy()
        region = archive["region"].copy()
        source_sha256 = str(archive["source_sha256"])
    assert source_sha256 == phase.a.sha
    assert weights.shape == phase.W.shape
    assert weights.min() >= 0
    assert np.abs(weights.sum(axis=1) - 1).max() < 1e-5
    allowed = (phase.I == 129) | (phase.I == 133)
    allowed_rows = np.zeros(len(weights), dtype=bool)
    allowed_rows[region] = True
    allowed &= allowed_rows[:, None]
    assert np.array_equal(weights[~allowed], phase.W[~allowed])

    rig, mesh = phase.setup()
    for bone in (129, 133):
        group = mesh.vertex_groups[phase.tag(bone)]
        values = (weights[region] * (phase.I[region] == bone)).sum(axis=1)
        for vertex, value in zip(region, values):
            group.add([int(vertex)], float(value), "REPLACE")
    for pose_bone in rig.pose.bones:
        for constraint in pose_bone.constraints:
            constraint.mute = True
        pose_bone.matrix_basis = phase.Matrix.Identity(4)

    focus = set(phase.focus.tolist())
    cases = []
    for flex, twist in args.poses:
        vertices, raw = phase.pose(rig, mesh, flex, twist, True)
        expected = phase.skin(phase.direct(flex, twist), weights)
        numeric_error = np.linalg.norm(vertices - expected, axis=1)
        diagnosis = phase.diagnose(vertices)
        diagnosis.pop("values")
        local = [
            pair for pair in diagnosis["collision_pairs"]
            if all(face in focus for face in pair)
        ]
        case = {
            "flex": flex,
            "twist": twist,
            "full_pairs": diagnosis["pairs"],
            "local_pairs": len(local),
            "full_collision_pairs": diagnosis["collision_pairs"],
            "numeric_max_error": float(numeric_error.max()),
            "matrix_max_error": float(max(raw.values())),
            "min_area": diagnosis["min_area"],
            "min_stretch": diagnosis["min_stretch"],
            "max_stretch": diagnosis["max_stretch"],
            "p95_strain": diagnosis["p95_strain"],
            "max_angle_change": diagnosis["max_angle_change"],
            "marked": diagnosis["marked"],
            "status": diagnosis["status"],
        }
        cases.append(case)
        print("VERIFY", flex, twist, case["full_pairs"], case["numeric_max_error"], flush=True)

    source_hash_unchanged = hashlib.sha256(phase.SRC.read_bytes()).hexdigest() == source_sha256
    result = {
        "blender": phase.bpy.app.version_string,
        "source_sha256": source_sha256,
        "source_hash_unchanged": source_hash_unchanged,
        "cases": cases,
        "total_full_pairs": sum(case["full_pairs"] for case in cases),
        "max_numeric_error": max(case["numeric_max_error"] for case in cases),
    }
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
    )


if __name__ == "__main__":
    main()
