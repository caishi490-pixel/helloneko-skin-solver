import os
"""Independent PMX copy verification via mmd_tools.core.pmx loaded by file path (package __init__ bypassed).

Read-only with respect to both PMX files. Never writes to any PMX path.
"""
import argparse
import hashlib
import importlib.util
import json
import logging
from pathlib import Path

import numpy as np

DEFAULT_MMD_PMX = Path(os.environ.get("HELLONEKO_MMD_PMX_INIT", "./vendor/blender_mmd_tools/mmd_tools/core/pmx/__init__.py"))
DEFAULT_ORIGINAL_PMX = Path(os.environ.get("HELLONEKO_ORIGINAL_PMX", "./assets/original.pmx"))
COUNT_KEYS = ("vertices", "faces", "textures", "materials", "bones", "morphs", "display", "rigids", "joints")
PARSER_DESCRIPTION = (
    "mmd_tools.core.pmx loaded directly by file path; package __init__ bypassed; "
    "Model.load called without struct.error catch; BoneWeight expanded by type"
)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compare_expanded_arrays(
    *,
    oi,
    ow,
    opos,
    ci,
    cw,
    cpos,
    counts_equal,
    faces_equal,
    full_stream_consumed,
    allowed_changed_vertices=None,
    scope="",
    original_sha256=None,
    candidate_sha256=None,
):
    oi = np.asarray(oi, dtype=int)
    ci = np.asarray(ci, dtype=int)
    ow = np.asarray(ow, dtype=float)
    cw = np.asarray(cw, dtype=float)
    opos = np.asarray(opos, dtype=float)
    cpos = np.asarray(cpos, dtype=float)

    positions_max_abs_diff = float(np.max(np.abs(opos - cpos)))
    bone_cols_equal = bool(oi.shape == ci.shape and all(np.array_equal(oi[:, i], ci[:, i]) for i in range(4)))
    weight_diff = np.abs(ow - cw).max(axis=1)
    changed_mask = weight_diff > 1e-7
    changed_indices = [int(i) for i in np.flatnonzero(changed_mask)]
    sum_err = float(np.max(np.abs(cw.sum(axis=1) - 1.0)))
    non_negative = bool(np.all(cw >= -1e-7))
    normalized = bool(sum_err < 2e-6)

    if allowed_changed_vertices is None:
        within_allowed = None
    else:
        allowed = set(int(v) for v in allowed_changed_vertices)
        within_allowed = all(i in allowed for i in changed_indices)

    counts_all_equal = bool(all(counts_equal.values()))
    stream_all_consumed = bool(all(full_stream_consumed.values()))

    passed = bool(
        stream_all_consumed
        and counts_all_equal
        and bool(faces_equal)
        and positions_max_abs_diff == 0.0
        and bone_cols_equal
        and non_negative
        and normalized
        and (within_allowed is not False)
    )

    return {
        "parser": PARSER_DESCRIPTION,
        "full_stream_consumed": dict(full_stream_consumed),
        "counts_equal": dict(counts_equal),
        "all_faces_equal": bool(faces_equal),
        "positions_max_abs_difference": positions_max_abs_diff,
        "bone_index_columns_equal": bone_cols_equal,
        "changed_vertices": int(changed_mask.sum()),
        "changed_vertex_indices": changed_indices,
        "max_weight_difference_vs_original": float(np.max(np.abs(ow - cw))),
        "candidate_weight_sum_max_error": sum_err,
        "candidate_weights_non_negative": non_negative,
        "candidate_weights_normalized": normalized,
        "changed_vertices_within_allowed": within_allowed,
        "original_sha256": original_sha256,
        "candidate_sha256": candidate_sha256,
        "passed": passed,
        "scope": scope,
    }


def _load_module(mmd_pmx_path):
    spec = importlib.util.spec_from_file_location("standalone_mmd_pmx", str(mmd_pmx_path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _strict_load(module, path):
    path = Path(path)
    with module.FileReadStream(str(path)) as fs:
        header = module.Header()
        header.load(fs)
        fs.setHeader(header)
        model = module.Model()
        model.load(fs)
        end = fs._FileStream__file_obj.tell()
        size = path.stat().st_size
    return model, end == size, size


def _expand_vertices(module, model):
    ids, ws, pos = [], [], []
    for v in model.vertices:
        w = v.weight
        b = list(w.bones)
        if w.type == module.BoneWeight.BDEF1:
            wt = [1.0]
        elif w.type == module.BoneWeight.BDEF2:
            wt = [w.weights[0], 1.0 - w.weights[0]]
        elif w.type == module.BoneWeight.BDEF4:
            wt = list(w.weights)
        elif w.type == module.BoneWeight.SDEF:
            q = w.weights.weight
            wt = [q, 1.0 - q]
        else:
            raise AssertionError(w.type)
        pos.append(list(v.co))
        b += [-1] * (4 - len(b))
        wt += [0.0] * (4 - len(wt))
        ids.append(b[:4])
        ws.append(wt[:4])
    return np.array(ids, dtype=int), np.array(ws, dtype=float), np.array(pos, dtype=float)


def verify_pmx_pair(
    candidate_path,
    original_path=DEFAULT_ORIGINAL_PMX,
    mmd_pmx_path=DEFAULT_MMD_PMX,
    allowed_changed_vertices=None,
    expected_candidate_sha256=None,
    expected_original_sha256=None,
    scope="Independent parser integrity check on a PMX weight-patch copy; not visual or MMD runtime acceptance.",
):
    logging.basicConfig(level=logging.CRITICAL)
    original_path = Path(original_path)
    candidate_path = Path(candidate_path)
    if candidate_path.resolve() == original_path.resolve():
        raise ValueError("candidate_path must not be the original PMX path")

    orig_sha_before = sha256_file(original_path)
    if expected_original_sha256 is not None and orig_sha_before != expected_original_sha256:
        raise AssertionError(f"original sha256 mismatch: {orig_sha_before} != {expected_original_sha256}")
    cand_sha_before = sha256_file(candidate_path)
    if expected_candidate_sha256 is not None and cand_sha_before != expected_candidate_sha256:
        raise AssertionError(f"candidate sha256 mismatch: {cand_sha_before} != {expected_candidate_sha256}")

    module = _load_module(mmd_pmx_path)
    om, o_consumed, _ = _strict_load(module, original_path)
    cm, c_consumed, _ = _strict_load(module, candidate_path)

    oi, ow, opos = _expand_vertices(module, om)
    ci, cw, cpos = _expand_vertices(module, cm)
    counts_equal = {k: len(getattr(om, k)) == len(getattr(cm, k)) for k in COUNT_KEYS}
    faces_equal = bool(om.faces == cm.faces)

    orig_sha_after = sha256_file(original_path)
    cand_sha_after = sha256_file(candidate_path)
    if orig_sha_after != orig_sha_before or cand_sha_after != cand_sha_before:
        raise AssertionError("PMX file hash changed during verification")

    result = compare_expanded_arrays(
        oi=oi,
        ow=ow,
        opos=opos,
        ci=ci,
        cw=cw,
        cpos=cpos,
        counts_equal=counts_equal,
        faces_equal=faces_equal,
        full_stream_consumed={"original": o_consumed, "candidate": c_consumed},
        allowed_changed_vertices=allowed_changed_vertices,
        scope=scope,
        original_sha256=orig_sha_before,
        candidate_sha256=cand_sha_before,
    )
    result["original_path"] = str(original_path.resolve())
    result["candidate_path"] = str(candidate_path.resolve())
    result["pmx_files_sha256_unchanged_on_disk"] = True
    result["original_sha256_unchanged_on_disk"] = orig_sha_before == orig_sha_after
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--original", type=Path, default=DEFAULT_ORIGINAL_PMX)
    parser.add_argument("--mmd-pmx", type=Path, default=DEFAULT_MMD_PMX)
    parser.add_argument("--allowed-vertices", type=str, default=None, help="Comma-separated vertex indices allowed to change")
    parser.add_argument("--expected-candidate-sha256", type=str, default=None)
    parser.add_argument("--expected-original-sha256", type=str, default=None)
    parser.add_argument("--scope", type=str, default="Independent parser integrity check on a PMX weight-patch copy; not visual or MMD runtime acceptance.")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    allowed = None
    if args.allowed_vertices:
        allowed = [int(x) for x in args.allowed_vertices.split(",") if x.strip()]

    if args.output is not None and args.output.exists() and not args.overwrite:
        raise FileExistsError(f"Refusing to overwrite existing output without --overwrite: {args.output}")

    result = verify_pmx_pair(
        args.candidate,
        original_path=args.original,
        mmd_pmx_path=args.mmd_pmx,
        allowed_changed_vertices=allowed,
        expected_candidate_sha256=args.expected_candidate_sha256,
        expected_original_sha256=args.expected_original_sha256,
        scope=args.scope,
    )
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    if not result["passed"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
