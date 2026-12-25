"""拼图 5a：稀疏权重差量补丁（weights.diff）序列化、安全不变量核验与无损回滚。"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from .adaptive_solver import RepairResult
from .scene_adapter import RigAssetSnapshot, write_weights_to_mesh


SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class WeightInvariantReport:
    valid: bool
    min_weight: float
    max_norm_error: float
    locked_violations: int
    outside_region_violations: int
    outside_bone_violations: int
    errors: tuple[str, ...]


def validate_weights_invariants(
    original_weights: np.ndarray,
    candidate_weights: np.ndarray,
    region: Sequence[int],
    active_bones: Sequence[int],
    locked_mask: np.ndarray | None = None,
    norm_tol: float = 1e-5,
    zero_tol: float = 1e-12,
) -> WeightInvariantReport:
    """核验阶段 02 全部安全红线：非负、行和归一化、锁定区零写入、区外零写入、非活跃骨零写入。"""
    errors: list[str] = []
    if original_weights.shape != candidate_weights.shape:
        return WeightInvariantReport(
            valid=False,
            min_weight=float("nan"),
            max_norm_error=float("inf"),
            locked_violations=-1,
            outside_region_violations=-1,
            outside_bone_violations=-1,
            errors=(f"Shape mismatch: {original_weights.shape} vs {candidate_weights.shape}",),
        )

    n_verts, n_bones = original_weights.shape
    min_w = float(candidate_weights.min()) if candidate_weights.size else 0.0
    if min_w < -1e-10:
        errors.append(f"Negative weight detected: min={min_w:.3e}")

    orig_sums = original_weights.sum(axis=1)
    cand_sums = candidate_weights.sum(axis=1)
    weighted = orig_sums > 1e-12
    max_norm_err = (
        float(np.max(np.abs(cand_sums[weighted] - orig_sums[weighted]))) if np.any(weighted) else 0.0
    )
    if max_norm_err > norm_tol:
        errors.append(f"Weight sum drift {max_norm_err:.3e} exceeds tolerance {norm_tol:.3e}")

    diff = np.abs(candidate_weights - original_weights)

    reg_mask = np.zeros(n_verts, dtype=bool)
    reg_idx = np.asarray(list(region), dtype=np.int32)
    if len(reg_idx):
        reg_mask[reg_idx] = True

    outside_reg_viol = int(np.count_nonzero(diff[~reg_mask] > zero_tol))
    if outside_reg_viol > 0:
        errors.append(f"{outside_reg_viol} weight entries modified outside editable region")

    bone_mask = np.zeros(n_bones, dtype=bool)
    bone_idx = np.asarray(list(active_bones), dtype=np.int32)
    if len(bone_idx):
        bone_mask[bone_idx] = True
    outside_bone_viol = int(np.count_nonzero(diff[:, ~bone_mask] > zero_tol))
    if outside_bone_viol > 0:
        errors.append(f"{outside_bone_viol} weight entries modified on non-active bones")

    locked_viol = 0
    if locked_mask is not None:
        lm = np.asarray(locked_mask, dtype=bool)
        locked_viol = int(np.count_nonzero(diff[lm] > zero_tol))
        if locked_viol > 0:
            errors.append(f"{locked_viol} weight entries modified on locked vertices")

    return WeightInvariantReport(
        valid=len(errors) == 0,
        min_weight=min_w,
        max_norm_error=max_norm_err,
        locked_violations=locked_viol,
        outside_region_violations=outside_reg_viol,
        outside_bone_violations=outside_bone_viol,
        errors=tuple(errors),
    )


def build_weights_diff(
    snapshot: RigAssetSnapshot,
    result: RepairResult,
    eps: float = 1e-8,
) -> dict[str, Any]:
    """构建可序列化为 JSON 的稀疏无损 weights.diff 差量补丁负载。"""
    entries: list[dict[str, Any]] = []
    orig = snapshot.weights
    cand = result.candidate_weights
    bone_names = snapshot.bone_names

    for v_idx in result.region.tolist():
        before_map: dict[str, float] = {}
        after_map: dict[str, float] = {}
        changed = False
        for b_idx in result.active_bones:
            w_old = float(orig[v_idx, b_idx])
            w_new = float(cand[v_idx, b_idx])
            if abs(w_new - w_old) > eps:
                changed = True
            if w_old > 0.0 or w_new > 0.0:
                bname = bone_names[b_idx]
                before_map[bname] = round(w_old, 8)
                after_map[bname] = round(w_new, 8)
        if changed:
            entries.append(
                {
                    "vertex": int(v_idx),
                    "before": before_map,
                    "after": after_map,
                }
            )

    invariants = validate_weights_invariants(
        snapshot.weights,
        result.candidate_weights,
        result.region,
        result.active_bones,
        locked_mask=snapshot.locked_mask,
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "mesh_name": snapshot.mesh_name,
        "armature_name": snapshot.armature_name,
        "asset_sha256": snapshot.asset_sha256,
        "status": result.status,
        "safe_to_apply": bool(result.safe_to_apply and invariants.valid),
        "triage_message": result.triage_message,
        "recommendation": result.recommendation,
        "active_bones": list(result.active_bone_names),
        "pose_labels": list(snapshot.pose_labels),
        "pose_frames": list(snapshot.pose_frames),
        "region_vertex_count": int(len(result.region)),
        "changed_vertex_count": len(entries),
        "evaluations": int(result.evaluations),
        "elapsed_sec": round(float(result.elapsed_sec), 4),
        "timed_out": bool(result.timed_out),
        "refinement_hits": int(result.refinement_hits),
        "invariants": {
            "valid": invariants.valid,
            "min_weight": invariants.min_weight,
            "max_norm_error": invariants.max_norm_error,
            "locked_violations": invariants.locked_violations,
            "outside_region_violations": invariants.outside_region_violations,
            "outside_bone_violations": invariants.outside_bone_violations,
            "errors": list(invariants.errors),
        },
        "metrics_before": {
            "total_collisions": int(result.baseline.total_collisions),
            "per_pose_collisions": list(result.baseline.per_pose_collisions),
            "smoothness": round(float(result.baseline.smoothness), 8),
        },
        "metrics_after": {
            "total_collisions": int(result.best.total_collisions),
            "per_pose_collisions": list(result.best.per_pose_collisions),
            "structural_cases": int(result.best.structural_cases),
            "structural_cost": round(float(result.best.structural_cost), 8),
            "quality_regressions": {k: round(float(v), 8) for k, v in result.best.quality_totals.items()},
            "smoothness": round(float(result.best.smoothness), 8),
            "weight_penalty": round(float(result.best.weight_penalty), 8),
        },
        "entries": entries,
    }


def save_weights_diff(diff_payload: dict[str, Any], path: str | Path) -> Path:
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(diff_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def load_weights_diff(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _apply_entries_to_array(
    weights: np.ndarray,
    bone_names: Sequence[str],
    diff_payload: dict[str, Any],
    direction: str,
) -> tuple[np.ndarray, list[int]]:
    if direction not in ("after", "before"):
        raise ValueError(f"direction must be 'after' or 'before', got {direction!r}")
    name_to_col = {name: idx for idx, name in enumerate(bone_names)}
    updated = np.asarray(weights, dtype=np.float64).copy()
    touched: list[int] = []

    for entry in diff_payload.get("entries", []):
        v_idx = int(entry["vertex"])
        if v_idx < 0 or v_idx >= updated.shape[0]:
            raise IndexError(f"Vertex index {v_idx} out of range for mesh with {updated.shape[0]} vertices.")
        target_map = entry[direction]
        other_map = entry["before" if direction == "after" else "after"]
        all_entry_bones = set(target_map.keys()) | set(other_map.keys())
        for bname in all_entry_bones:
            if bname not in name_to_col:
                raise KeyError(f"Bone '{bname}' from weights.diff not found in target rig.")
            col = name_to_col[bname]
            updated[v_idx, col] = float(target_map.get(bname, 0.0))
        touched.append(v_idx)

    return updated, sorted(set(touched))


def apply_diff_to_weights(
    weights: np.ndarray,
    bone_names: Sequence[str],
    diff_payload: dict[str, Any],
) -> tuple[np.ndarray, list[int]]:
    """将稀疏 weights.diff 正向应用到权重矩阵。"""
    return _apply_entries_to_array(weights, bone_names, diff_payload, direction="after")


def rollback_diff_on_weights(
    weights: np.ndarray,
    bone_names: Sequence[str],
    diff_payload: dict[str, Any],
) -> tuple[np.ndarray, list[int]]:
    """依据稀疏 weights.diff 将权重矩阵无损回滚到修改前状态。"""
    return _apply_entries_to_array(weights, bone_names, diff_payload, direction="before")


def apply_diff_to_mesh(mesh_obj, arm_obj, diff_payload: dict[str, Any]) -> int:
    """将稀疏 weights.diff 直接应用到 Blender 网格（仅触碰被改动顶点）。"""
    from .scene_adapter import read_deform_weights

    bone_names, _, current_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    updated_w, touched = apply_diff_to_weights(current_w, bone_names, diff_payload)
    if not touched:
        return 0
    return write_weights_to_mesh(mesh_obj, bone_names, updated_w, vertex_indices=touched)


def rollback_diff_on_mesh(mesh_obj, arm_obj, diff_payload: dict[str, Any]) -> int:
    """依据稀疏 weights.diff 将 Blender 网格权重无损还原至原始绑定。"""
    from .scene_adapter import read_deform_weights

    bone_names, _, current_w, _, _ = read_deform_weights(mesh_obj, arm_obj)
    restored_w, touched = rollback_diff_on_weights(current_w, bone_names, diff_payload)
    if not touched:
        return 0
    return write_weights_to_mesh(mesh_obj, bone_names, restored_w, vertex_indices=touched)
