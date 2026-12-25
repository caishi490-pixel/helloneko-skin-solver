"""拼图 4：自适应多尺度 K 骨单纯形求解器（含 CPU 时间预算早停与无解分流诊断）。

核心求解流程：
1. 基线评估 + 沿活跃骨对的均匀方向试探 + 预算内随机单纯形探索。
2. 跨活跃骨对的粗尺度逐顶点坐标扫描（步长 0.1）。
3. 自动敏感边界检测 + 自适应多尺度局部细扫（0.02 -> 0.005 + 边界二分逼近），
   精准咬住类似 0.80 -> 0.82 的极窄有效零退步窗口。
4. 稀疏化回弹收尾，尽可能将非必要修改顶点还原，产出极简干净的 weights.diff。
5. 严格墙钟 CPU 时间预算管控，支持随时安全早停。
6. 明确分流结论：SOLVED / PARTIAL_REDUCED / INFEASIBLE_NEED_HELPER_OR_SHAPEKEY。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import time
from typing import Sequence

import numpy as np

from .auto_diagnose import LocalCollisionContext, build_editable_region
from .inter_object_clip import InterObjectCollisionContext
from .scene_adapter import RigAssetSnapshot
from .simplex_skin import (
    DeformationMetricContext,
    IncrementalLBSContext,
    SimplexSmoothnessContext,
    apply_simplex_redistribution,
    infer_active_bones_for_region,
    project_rows_to_simplex,
    quality_regression,
)


@dataclass(frozen=True)
class SolverConfig:
    seed: int = 20261221
    random_iterations: int = 600
    coarse_sweeps: int = 1
    coarse_step: float = 0.10
    medium_step: float = 0.02
    fine_step: float = 0.005
    bisection_steps: int = 5
    time_budget_sec: float = 15.0
    max_active_bones: int = 4
    allow_structural_regression: bool = False
    sparsify_solution: bool = True
    rest_coincident_eps: float = 1e-5
    enable_self_collision: bool = True
    enable_inter_collision: bool = True
    check_holdout_interpolations: bool = True


@dataclass
class EvaluationSummary:
    total_collisions: int
    per_pose_collisions: list[int]
    structural_cases: int
    structural_cost: float
    quality_totals: dict[str, float]
    smoothness: float
    weight_penalty: float
    objective: float
    per_pose_metrics: list[dict[str, float | int]] = field(default_factory=list)
    self_collisions: int = 0
    inter_clip_count: int = 0
    max_penetration_mm: float = 0.0
    sum_penetration_mm: float = 0.0


@dataclass
class RepairResult:
    status: str  # "ALREADY_CLEAN" | "SOLVED" | "PARTIAL_REDUCED" | "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY"
    safe_to_apply: bool
    triage_message: str
    recommendation: str
    region: np.ndarray
    focus_faces: np.ndarray
    active_bones: tuple[int, ...]
    active_bone_names: tuple[str, ...]
    baseline: EvaluationSummary
    best: EvaluationSummary
    best_shares: np.ndarray
    candidate_weights: np.ndarray
    changed_vertex_count: int
    evaluations: int
    elapsed_sec: float
    timed_out: bool
    sensitive_vertices: list[int]
    refinement_hits: int
    holdout_collisions: int = 0
    holdout_max_penetration_mm: float = 0.0


def compute_objective(
    total_collisions: int,
    structural_cases: int,
    structural_cost: float,
    marked_regression: float,
    smoothness: float,
    weight_penalty: float,
    sum_penetration_mm: float = 0.0,
) -> float:
    """严格字典序零退步目标函数（附带跨物体连续穿透深度梯度引导）。"""
    return (
        float(total_collisions) * 1e9
        + float(sum_penetration_mm) * 1e7
        + float(structural_cases) * 1e6
        + float(structural_cost) * 1e4
        + float(marked_regression) * 100.0
        + float(smoothness)
        + float(weight_penalty)
    )


class _QualityEvaluator:
    """同时支持单网格自交与双网格跨物体穿透的快速增量评估器。"""

    def __init__(
        self,
        lbs: IncrementalLBSContext,
        collision_ctx: LocalCollisionContext | None,
        metric_ctx: DeformationMetricContext,
        smooth_ctx: SimplexSmoothnessContext,
        inter_ctx: InterObjectCollisionContext | None = None,
    ):
        self.lbs = lbs
        self.collision_ctx = collision_ctx
        self.inter_ctx = inter_ctx
        self.metric_ctx = metric_ctx
        self.smooth_ctx = smooth_ctx
        self.n_poses = lbs.baseline_poses.shape[0]
        self.reference_metrics = [
            metric_ctx.evaluate(lbs.baseline_poses[p]) for p in range(self.n_poses)
        ]
        self.evaluations = 0

    def evaluate(
        self,
        candidate_shares: np.ndarray,
        max_allowed_collisions: int | None = None,
        include_metrics: bool = False,
    ) -> EvaluationSummary | None:
        self.evaluations += 1
        total_collisions = 0
        self_collisions = 0
        inter_clip_count = 0
        max_pen_mm = 0.0
        sum_pen_mm = 0.0
        per_pose_collisions: list[int] = []
        structural_cases = 0
        structural_cost = 0.0
        quality_totals = {"area": 0.0, "compression": 0.0, "stretch": 0.0, "angle": 0.0, "marked": 0.0}
        per_pose_metrics: list[dict[str, float | int]] = []

        for p in range(self.n_poses):
            verts = self.lbs.skin_pose(p, candidate_shares)
            sc = self.collision_ctx.collision_count(verts) if self.collision_ctx is not None else 0
            if self.inter_ctx is not None:
                ic, p_max_mm, p_sum_mm = self.inter_ctx.evaluate_pose(p, verts)
            else:
                ic, p_max_mm, p_sum_mm = 0, 0.0, 0.0

            pose_col = sc + ic
            self_collisions += sc
            inter_clip_count += ic
            total_collisions += pose_col
            max_pen_mm = max(max_pen_mm, p_max_mm)
            sum_pen_mm += p_sum_mm

            if max_allowed_collisions is not None and total_collisions > max_allowed_collisions:
                return None
            per_pose_collisions.append(pose_col)

            current = self.metric_ctx.evaluate(verts)
            if include_metrics:
                per_pose_metrics.append(current)
            ref = self.reference_metrics[p]
            reg = quality_regression(ref, current)
            for key in quality_totals:
                quality_totals[key] += float(reg[key])

            structural = (
                float(reg["area"]) / max(float(ref["min_area"]), 0.05)
                + float(reg["compression"]) / max(float(ref["min_stretch"]), 0.05)
                + float(reg["stretch"]) / max(float(ref["max_stretch"]), 1.0)
                + float(reg["angle"]) / 180.0
            )
            structural_cost += structural
            if any(
                float(reg[key]) > (0.005 if key == "angle" else 1e-6)
                for key in ("area", "compression", "stretch", "angle")
            ):
                structural_cases += 1

        smoothness = self.smooth_ctx.evaluate(candidate_shares)
        penalty = self.lbs.weight_delta_l2(candidate_shares)
        obj = compute_objective(
            total_collisions,
            structural_cases,
            structural_cost,
            quality_totals["marked"],
            smoothness,
            penalty,
            sum_penetration_mm=sum_pen_mm,
        )
        return EvaluationSummary(
            total_collisions=total_collisions,
            per_pose_collisions=per_pose_collisions,
            structural_cases=structural_cases,
            structural_cost=float(structural_cost),
            quality_totals=quality_totals,
            smoothness=smoothness,
            weight_penalty=penalty,
            objective=obj,
            per_pose_metrics=per_pose_metrics,
            self_collisions=self_collisions,
            inter_clip_count=inter_clip_count,
            max_penetration_mm=float(max_pen_mm),
            sum_penetration_mm=float(sum_pen_mm),
        )


def _pair_shift(shares: np.ndarray, idx: int, a: int, b: int, t: float) -> np.ndarray:
    """在保持其余骨骼份额不变的前提下，将顶点 idx 上骨对 (a, b) 的总份额按比例 t ∈ [0, 1] 重新分配。"""
    cand = shares.copy()
    pair_mass = float(shares[idx, a] + shares[idx, b])
    if pair_mass <= 1e-12:
        return cand
    t_clamped = float(np.clip(t, 0.0, 1.0))
    cand[idx, a] = pair_mass * (1.0 - t_clamped)
    cand[idx, b] = pair_mass * t_clamped
    return cand


def _triage_outcome(
    baseline: EvaluationSummary,
    best: EvaluationSummary,
    allow_structural_regression: bool,
) -> tuple[str, bool, str, str]:
    """对求解结果进行分级验收，并将局部权重物理无解的关节分流至辅助骨/矫正形态键方案。"""
    if baseline.total_collisions == 0:
        return (
            "ALREADY_CLEAN",
            False,
            "No self-intersections detected across sampled poses; original skinning is already clean.",
            "No weight edits required.",
        )

    no_struct_reg = best.structural_cases == 0 and best.quality_totals["marked"] <= 0.0
    strictly_clean = best.total_collisions == 0 and (no_struct_reg or allow_structural_regression)

    if strictly_clean:
        return (
            "SOLVED",
            True,
            (
                f"Solved all {baseline.total_collisions} collision pair(s) -> 0 with "
                f"{best.structural_cases} structural regression(s)."
            ),
            "Safe to preview and apply to mesh (sparse weights.diff ready for rollback).",
        )

    if best.total_collisions < baseline.total_collisions and (no_struct_reg or allow_structural_regression):
        return (
            "PARTIAL_REDUCED",
            False,
            (
                f"Reduced collisions from {baseline.total_collisions} to {best.total_collisions} "
                f"without hard structural regression, but residual self-intersection remains."
            ),
            (
                "Review side-by-side preview before applying; if residual crease persists, "
                "escalate this joint to a half-angle helper bone or corrective shape key (Stage 04)."
            ),
        )

    # 碰撞已完全清零、无新增风险面片且仅有轻微形变波动 -> 交由人工并排预览确认
    if (
        best.total_collisions == 0
        and best.quality_totals["marked"] <= 0.0
        and best.structural_cost < 0.15
    ):
        return (
            "PARTIAL_REDUCED",
            False,
            (
                f"Eliminated all {baseline.total_collisions} collision pair(s) -> 0 with 0 new risky faces, "
                f"with minor strain trade-off (structural_cost={best.structural_cost:.4f})."
            ),
            (
                "Inspect side-by-side preview; enable 'Allow Partial Apply' if the silhouette looks clean, "
                "or escalate to a helper bone/corrective shape key for zero strain trade-off."
            ),
        )

    reason_parts = []
    if best.total_collisions >= baseline.total_collisions:
        reason_parts.append(
            f"collisions remained {best.total_collisions} (baseline {baseline.total_collisions})"
        )
    if best.structural_cases > 0 or best.quality_totals["marked"] > 0:
        reason_parts.append(
            f"reducing collision triggered deformation regressions "
            f"(structural_cases={best.structural_cases}, marked+={int(best.quality_totals['marked'])})"
        )
    detail = "; ".join(reason_parts) or "local K-bone simplex space contains no zero-regression solution"
    return (
        "INFEASIBLE_NEED_HELPER_OR_SHAPEKEY",
        False,
        f"Local weight redistribution cannot safely resolve this pose: {detail}.",
        (
            "Do not force weight edits. Escalate this joint to Stage 04: "
            "add a half-angle/twist helper bone or a pose-driven corrective shape key."
        ),
    )


def _interpolate_channels_midpoint(ch0: np.ndarray, ch1: np.ndarray) -> np.ndarray:
    """计算两个姿态通道矩阵之间经 SVD 正交化的 0.5 中点插值骨骼矩阵。"""
    n_bones = ch0.shape[0]
    mid = np.tile(np.eye(4, dtype=np.float64), (n_bones, 1, 1))
    for b in range(n_bones):
        m_avg = 0.5 * (ch0[b] + ch1[b])
        u, _, vt = np.linalg.svd(m_avg[:3, :3])
        r = u @ vt
        if np.linalg.det(r) < 0.0:
            u[:, -1] *= -1.0
            r = u @ vt
        mid[b, :3, :3] = r
        mid[b, :3, 3] = m_avg[:3, 3]
    return mid


def verify_holdout_interpolations(
    snapshot: RigAssetSnapshot,
    candidate_weights: np.ndarray,
    focus_faces: np.ndarray,
    collision_ctx: LocalCollisionContext | None = None,
    collider_snapshot: RigAssetSnapshot | None = None,
    monitored_collider_verts: np.ndarray | None = None,
) -> tuple[int, float]:
    """对相邻采样帧的 0.5 中间插值姿态进行留出核验（Holdout Audit），防止权重过拟合。"""
    from .inter_object_clip import measure_inter_object_clipping
    from .simplex_skin import full_lbs_skin

    n_poses = snapshot.pose_channels.shape[0]
    if n_poses < 2:
        return 0, 0.0

    total_holdout_cols = 0
    max_pen_mm = 0.0
    for p in range(n_poses - 1):
        mid_ch = _interpolate_channels_midpoint(snapshot.pose_channels[p], snapshot.pose_channels[p + 1])
        g_verts = full_lbs_skin(snapshot.rest_verts, candidate_weights, mid_ch)
        if collision_ctx is not None:
            total_holdout_cols += collision_ctx.collision_count(g_verts)
        if collider_snapshot is not None and monitored_collider_verts is not None and len(monitored_collider_verts):
            c_verts = full_lbs_skin(collider_snapshot.rest_verts, collider_snapshot.weights, mid_ch)
            rep = measure_inter_object_clipping(
                g_verts,
                snapshot.triangles,
                c_verts,
                collider_snapshot.triangles,
                monitored_collider_verts,
                prefer_bvh=True,
            )
            total_holdout_cols += rep.clipping_count
            max_pen_mm = max(max_pen_mm, rep.max_penetration_mm)
    return total_holdout_cols, float(max_pen_mm)


def solve_local_skin_repair(
    snapshot: RigAssetSnapshot,
    region: Sequence[int],
    focus_faces: Sequence[int],
    active_bones: Sequence[int] | None = None,
    seed_vertices: Sequence[int] | None = None,
    config: SolverConfig | None = None,
    excluded_collision_pairs: set[tuple[int, int]] | None = None,
    inter_object_ctx: InterObjectCollisionContext | None = None,
    borrowed_bones: Sequence[int] | None = None,
    collider_snapshot: RigAssetSnapshot | None = None,
    monitored_collider_verts: np.ndarray | None = None,
) -> RepairResult:
    """运行完整的自适应多尺度 K 骨单纯形局部权重修复求解器。"""
    t0 = time.perf_counter()
    cfg = config or SolverConfig()
    deadline = t0 + max(0.05, float(cfg.time_budget_sec))

    region_arr = np.unique(np.asarray(list(region), dtype=np.int32))
    focus_arr = np.unique(np.asarray(list(focus_faces), dtype=np.int32))
    if len(region_arr) == 0:
        raise ValueError("Editable region is empty (all candidate vertices may be locked).")

    if active_bones is None:
        base_bones = list(
            infer_active_bones_for_region(
                snapshot.weights,
                region_arr,
                max_bones=cfg.max_active_bones,
                bone_parents=snapshot.bone_parents,
            )
        )
        # 跨物体智能借骨：将顶穿衣物的身体主导骨自动纳入 K 骨单纯形候选池
        if borrowed_bones:
            for b in borrowed_bones:
                b_int = int(b)
                if b_int not in base_bones:
                    if len(base_bones) < cfg.max_active_bones:
                        base_bones.append(b_int)
                    else:
                        base_bones[-1] = b_int
                        break
        chosen_bones = tuple(base_bones)
    else:
        chosen_bones = tuple(int(b) for b in active_bones)
        if len(chosen_bones) < 2:
            raise ValueError("At least 2 active bones are required.")

    active_bone_names = tuple(snapshot.bone_names[b] for b in chosen_bones)

    lbs = IncrementalLBSContext.build(
        snapshot.rest_verts,
        snapshot.weights,
        snapshot.pose_channels,
        region_arr,
        chosen_bones,
        preserve_volume=snapshot.preserve_volume,
    )
    collision_ctx = (
        LocalCollisionContext(
            snapshot.rest_verts,
            snapshot.triangles,
            focus_arr,
            rest_coincident_eps=cfg.rest_coincident_eps,
            excluded_pairs=excluded_collision_pairs,
        )
        if cfg.enable_self_collision
        else None
    )
    active_inter_ctx = inter_object_ctx if cfg.enable_inter_collision else None
    metric_ctx = DeformationMetricContext(snapshot.rest_verts, snapshot.triangles, focus_arr)
    smooth_ctx = SimplexSmoothnessContext(
        snapshot.triangles,
        snapshot.weights,
        region_arr,
        chosen_bones,
    )
    evaluator = _QualityEvaluator(lbs, collision_ctx, metric_ctx, smooth_ctx, inter_ctx=active_inter_ctx)

    original_shares = lbs.original_shares.copy()
    baseline = evaluator.evaluate(original_shares, max_allowed_collisions=None, include_metrics=True)
    assert baseline is not None

    best_shares = original_shares.copy()
    best_eval = baseline
    timed_out = False

    def _is_better(ev: EvaluationSummary, cur: EvaluationSummary) -> bool:
        return (ev.objective, ev.weight_penalty) < (cur.objective, cur.weight_penalty)

    def _consider(raw_shares: np.ndarray) -> tuple[bool, EvaluationSummary | None]:
        nonlocal best_shares, best_eval
        cand = project_rows_to_simplex(raw_shares)
        cand[~lbs.active_mask] = original_shares[~lbs.active_mask]
        ev = evaluator.evaluate(cand, max_allowed_collisions=best_eval.total_collisions)
        if ev is None:
            return False, None
        if _is_better(ev, best_eval):
            best_shares = cand.copy()
            best_eval = ev
            return True, ev
        return False, ev

    active_rows = np.flatnonzero(lbs.active_mask)
    k_bones = len(chosen_bones)
    bone_pairs = list(itertools.combinations(range(k_bones), 2))

    # 若基线已经零穿插或无活跃可编辑顶点，直接跳过搜索
    if baseline.total_collisions == 0 or len(active_rows) == 0:
        cand_weights = apply_simplex_redistribution(
            snapshot.weights, region_arr, chosen_bones, best_shares
        )
        status, safe, msg, rec = _triage_outcome(baseline, best_eval, cfg.allow_structural_regression)
        return RepairResult(
            status=status,
            safe_to_apply=safe,
            triage_message=msg,
            recommendation=rec,
            region=region_arr,
            focus_faces=focus_arr,
            active_bones=chosen_bones,
            active_bone_names=active_bone_names,
            baseline=baseline,
            best=best_eval,
            best_shares=best_shares,
            candidate_weights=cand_weights,
            changed_vertex_count=0,
            evaluations=evaluator.evaluations,
            elapsed_sec=time.perf_counter() - t0,
            timed_out=False,
            sensitive_vertices=[],
            refinement_hits=0,
        )

    # ---- 阶段 A：骨对方向平移初始化 + 随机单纯形探索 ----
    for a, b in bone_pairs:
        for offset in np.linspace(-0.6, 0.6, 25):
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            cand = original_shares.copy()
            cand[:, a] = original_shares[:, a] - offset
            cand[:, b] = original_shares[:, b] + offset
            _consider(cand)
        if timed_out:
            break

    rng = np.random.default_rng(cfg.seed)
    exploration = min(max(1, cfg.random_iterations // 4), cfg.random_iterations)
    for it in range(cfg.random_iterations):
        if time.perf_counter() >= deadline:
            timed_out = True
            break
        if it < exploration:
            noise = rng.uniform(-0.45, 0.45, size=original_shares.shape)
            cand = original_shares + noise
        else:
            scale = 0.12 if it < int(cfg.random_iterations * 0.65) else 0.04
            cand = best_shares + rng.normal(0.0, scale, size=best_shares.shape)
        _consider(cand)

    # ---- 阶段 B：粗尺度逐顶点坐标扫描（步长 0.1）+ 敏感边界自动检测 ----
    seed_set = set(int(v) for v in seed_vertices) if seed_vertices is not None else set()
    sensitive_tasks: dict[tuple[int, int, int], tuple[float, float]] = {}

    coarse_steps = max(2, int(round(1.0 / max(cfg.coarse_step, 1e-3))))
    coarse_grid = np.linspace(0.0, 1.0, coarse_steps + 1)

    for _ in range(max(1, int(cfg.coarse_sweeps))):
        if time.perf_counter() >= deadline:
            timed_out = True
            break
        for idx in active_rows.tolist():
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            v_global = int(region_arr[idx])
            for a, b in bone_pairs:
                pair_mass = float(best_shares[idx, a] + best_shares[idx, b])
                if pair_mass <= 1e-8:
                    continue
                cur_t = float(best_shares[idx, b]) / pair_mass
                grid_evals: list[tuple[float, int | None, float]] = []
                improved_here = False
                for t_val in coarse_grid.tolist():
                    if time.perf_counter() >= deadline:
                        timed_out = True
                        break
                    cand = _pair_shift(best_shares, idx, a, b, t_val)
                    # 粗扫阶段关闭碰撞剪枝，以便完整捕捉碰撞跃变边界
                    ev = evaluator.evaluate(cand, max_allowed_collisions=None)
                    assert ev is not None
                    grid_evals.append((t_val, ev.total_collisions, ev.objective))
                    if _is_better(ev, best_eval):
                        best_shares = cand.copy()
                        best_eval = ev
                        improved_here = True
                        cur_t = t_val

                if timed_out:
                    break

                # 敏感边界判定：此处触发更新、或粗网格碰撞数发生跃变、或本身为碰撞种子顶点
                col_counts = [c for _, c, _ in grid_evals if c is not None]
                has_transition = len(set(col_counts)) > 1
                is_seed = v_global in seed_set
                if improved_here or has_transition or is_seed:
                    if is_seed and best_eval.total_collisions > 0 and not has_transition:
                        # 种子点在粗网格上碰撞平坦未归零时，放开全区间 [0, 1] 做中尺度细扫防漏窗
                        lo, hi = 0.0, 1.0
                    else:
                        # 锁定当前最优点与任意碰撞跃变边界构成的细扫区间
                        lo = max(0.0, cur_t - cfg.coarse_step)
                        hi = min(1.0, cur_t + cfg.coarse_step)
                        for g_i in range(len(grid_evals) - 1):
                            t1, c1, _ = grid_evals[g_i]
                            t2, c2, _ = grid_evals[g_i + 1]
                            if c1 != c2:
                                lo = min(lo, t1)
                                hi = max(hi, t2)
                    sensitive_tasks[(idx, a, b)] = (lo, hi)

    # ---- 阶段 C：敏感边界自适应多尺度细扫（0.02 -> 0.005 + 跃变区间二分逼近） ----
    refinement_hits = 0
    # 优先精修直接参与碰撞的种子顶点
    ordered_tasks = sorted(
        sensitive_tasks.items(),
        key=lambda item: (0 if int(region_arr[item[0][0]]) in seed_set else 1, item[0]),
    )

    for (idx, a, b), (lo, hi) in ordered_tasks:
        if time.perf_counter() >= deadline:
            timed_out = True
            break
        pair_mass = float(best_shares[idx, a] + best_shares[idx, b])
        if pair_mass <= 1e-8:
            continue

        # 中尺度局部扫描（默认步长 0.02）
        med_step = max(cfg.medium_step, 1e-4)
        n_med = max(3, int(round((hi - lo) / med_step)) + 1)
        med_grid = np.linspace(lo, hi, n_med)
        med_trace: list[tuple[float, int, float]] = []
        best_t = float(best_shares[idx, b]) / pair_mass

        for t_val in med_grid.tolist():
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            cand = _pair_shift(best_shares, idx, a, b, t_val)
            ev = evaluator.evaluate(cand, max_allowed_collisions=None)
            assert ev is not None
            med_trace.append((t_val, ev.total_collisions, ev.objective))
            if _is_better(ev, best_eval):
                best_shares = cand.copy()
                best_eval = ev
                best_t = t_val
                refinement_hits += 1

        if timed_out:
            break

        # 精尺度局部扫描（默认步长 0.005）
        fine_step = max(cfg.fine_step, 1e-4)
        fine_lo = max(0.0, best_t - med_step)
        fine_hi = min(1.0, best_t + med_step)
        n_fine = max(3, int(round((fine_hi - fine_lo) / fine_step)) + 1)
        for t_val in np.linspace(fine_lo, fine_hi, n_fine).tolist():
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            cand = _pair_shift(best_shares, idx, a, b, t_val)
            improved, _ = _consider(cand)
            if improved:
                best_t = t_val
                refinement_hits += 1

        if timed_out:
            break

        # 对中尺度扫描中发现的碰撞跃变区间执行自适应二分逼近
        for g_i in range(len(med_trace) - 1):
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            t_left, c_left, _ = med_trace[g_i]
            t_right, c_right, _ = med_trace[g_i + 1]
            if c_left == c_right:
                continue
            bl, br = t_left, t_right
            cl, cr = c_left, c_right
            for _ in range(max(0, int(cfg.bisection_steps))):
                if time.perf_counter() >= deadline:
                    timed_out = True
                    break
                mid = 0.5 * (bl + br)
                cand = _pair_shift(best_shares, idx, a, b, mid)
                ev = evaluator.evaluate(cand, max_allowed_collisions=None)
                assert ev is not None
                if _is_better(ev, best_eval):
                    best_shares = cand.copy()
                    best_eval = ev
                    refinement_hits += 1
                if ev.total_collisions == cl:
                    bl, cl = mid, ev.total_collisions
                else:
                    br, cr = mid, ev.total_collisions

    # ---- 阶段 D：稀疏化回弹（还原不影响目标最优性的非必要微小修改） ----
    if cfg.sparsify_solution and time.perf_counter() < deadline:
        diffs = np.max(np.abs(best_shares - original_shares), axis=1)
        changed_order = np.argsort(diffs)
        for idx in changed_order.tolist():
            if diffs[idx] <= 1e-9:
                continue
            if time.perf_counter() >= deadline:
                timed_out = True
                break
            cand = best_shares.copy()
            cand[idx] = original_shares[idx]
            ev = evaluator.evaluate(cand, max_allowed_collisions=best_eval.total_collisions)
            if ev is not None and (
                ev.total_collisions <= best_eval.total_collisions
                and ev.structural_cases <= best_eval.structural_cases
                and ev.structural_cost <= best_eval.structural_cost + 1e-9
                and ev.quality_totals["marked"] <= best_eval.quality_totals["marked"]
                and ev.objective <= best_eval.objective + 1e-6
            ):
                best_shares = cand
                best_eval = ev

    # 附带逐姿态完整形变指标的最终核验评估
    final_eval = evaluator.evaluate(best_shares, max_allowed_collisions=None, include_metrics=True)
    assert final_eval is not None

    candidate_weights = apply_simplex_redistribution(
        snapshot.weights, region_arr, chosen_bones, best_shares
    )
    changed_rows = np.any(np.abs(candidate_weights - snapshot.weights) > 1e-8, axis=1)
    changed_vertex_count = int(np.count_nonzero(changed_rows))

    status, safe_to_apply, triage_msg, recommendation = _triage_outcome(
        baseline, final_eval, cfg.allow_structural_regression
    )

    holdout_cols = 0
    holdout_pen_mm = 0.0
    if cfg.check_holdout_interpolations and snapshot.pose_channels.shape[0] >= 2 and final_eval.total_collisions == 0:
        holdout_cols, holdout_pen_mm = verify_holdout_interpolations(
            snapshot,
            candidate_weights,
            focus_arr,
            collision_ctx=collision_ctx,
            collider_snapshot=collider_snapshot,
            monitored_collider_verts=monitored_collider_verts,
        )

    sensitive_verts = sorted({int(region_arr[idx]) for idx, _, _ in sensitive_tasks})

    return RepairResult(
        status=status,
        safe_to_apply=safe_to_apply,
        triage_message=triage_msg,
        recommendation=recommendation,
        region=region_arr,
        focus_faces=focus_arr,
        active_bones=chosen_bones,
        active_bone_names=active_bone_names,
        baseline=baseline,
        best=final_eval,
        best_shares=best_shares,
        candidate_weights=candidate_weights,
        changed_vertex_count=changed_vertex_count,
        evaluations=evaluator.evaluations,
        elapsed_sec=time.perf_counter() - t0,
        timed_out=timed_out,
        sensitive_vertices=sensitive_verts,
        refinement_hits=refinement_hits,
        holdout_collisions=holdout_cols,
        holdout_max_penetration_mm=holdout_pen_mm,
    )


def solve_multi_island_batch(
    snapshot: RigAssetSnapshot,
    seed_clusters: Sequence[np.ndarray],
    expand_rings: int = 1,
    focus_extra_rings: int = 2,
    config: SolverConfig | None = None,
    excluded_collision_pairs: set[tuple[int, int]] | None = None,
    collider_snapshot: RigAssetSnapshot | None = None,
    monitored_collider_verts: np.ndarray | None = None,
    borrowed_bones: Sequence[int] | None = None,
) -> tuple[np.ndarray, list[RepairResult]]:
    """按拓扑连通孤岛顺序逐个求解并累加安全权重补丁。"""
    cfg = config or SolverConfig()
    running_weights = snapshot.weights.copy()
    results: list[RepairResult] = []
    n_clusters = max(1, len(seed_clusters))
    per_cluster_budget = max(1.0, float(cfg.time_budget_sec) / float(n_clusters))

    for seeds in seed_clusters:
        if len(seeds) == 0:
            continue
        cur_snap = RigAssetSnapshot(
            mesh_name=snapshot.mesh_name,
            armature_name=snapshot.armature_name,
            rest_verts=snapshot.rest_verts,
            triangles=snapshot.triangles,
            bone_names=snapshot.bone_names,
            bone_parents=snapshot.bone_parents,
            weights=running_weights,
            raw_weight_sums=snapshot.raw_weight_sums,
            pose_channels=snapshot.pose_channels,
            pose_labels=snapshot.pose_labels,
            pose_frames=snapshot.pose_frames,
            mesh_to_arm=snapshot.mesh_to_arm,
            arm_to_mesh=snapshot.arm_to_mesh,
            locked_mask=snapshot.locked_mask,
            asset_sha256=snapshot.asset_sha256,
            preserve_volume=snapshot.preserve_volume,
        )
        region, focus_faces = build_editable_region(
            cur_snap.triangles,
            len(cur_snap.rest_verts),
            seeds,
            expand_rings=expand_rings,
            focus_extra_rings=focus_extra_rings,
            locked_mask=cur_snap.locked_mask,
        )
        if len(region) == 0:
            continue

        inter_ctx = None
        if collider_snapshot is not None and monitored_collider_verts is not None and len(monitored_collider_verts):
            inter_ctx = InterObjectCollisionContext(
                cur_snap.triangles,
                focus_faces,
                collider_snapshot,
                monitored_collider_verts,
            )

        sub_cfg = SolverConfig(
            seed=cfg.seed,
            random_iterations=cfg.random_iterations,
            coarse_sweeps=cfg.coarse_sweeps,
            coarse_step=cfg.coarse_step,
            medium_step=cfg.medium_step,
            fine_step=cfg.fine_step,
            bisection_steps=cfg.bisection_steps,
            time_budget_sec=per_cluster_budget,
            max_active_bones=cfg.max_active_bones,
            allow_structural_regression=cfg.allow_structural_regression,
            sparsify_solution=cfg.sparsify_solution,
            rest_coincident_eps=cfg.rest_coincident_eps,
            enable_self_collision=cfg.enable_self_collision,
            enable_inter_collision=cfg.enable_inter_collision,
            check_holdout_interpolations=cfg.check_holdout_interpolations,
        )
        res = solve_local_skin_repair(
            cur_snap,
            region=region,
            focus_faces=focus_faces,
            seed_vertices=seeds,
            config=sub_cfg,
            excluded_collision_pairs=excluded_collision_pairs,
            inter_object_ctx=inter_ctx,
            borrowed_bones=borrowed_bones,
            collider_snapshot=collider_snapshot,
            monitored_collider_verts=monitored_collider_verts,
        )
        results.append(res)
        if res.safe_to_apply or (res.status == "PARTIAL_REDUCED" and res.best.total_collisions < res.baseline.total_collisions):
            running_weights = res.candidate_weights.copy()

    return running_weights, results
