"""跨骨架 L <-> R 左右对称自动镜像修复引擎。

自动匹配全球主流 3D 骨架命名规范（Blender/Rigify 的 .L/.R、VRM/Unity/UE 的 _L/_R 与 Left/Right、
MMD/PMX 日中文骨架的 左/右），在静止空间按对称轴镜像匹配对侧顶点，无损镜像局部权重修改。
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Sequence

import numpy as np


_PAIR_PATTERNS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    # 后缀 .L / .R（Blender / Rigify / Auto-Rig Pro）
    (re.compile(r"^(.*?)(\.L)(\.\d+)?$"), ".L", ".R"),
    (re.compile(r"^(.*?)(\.R)(\.\d+)?$"), ".R", ".L"),
    (re.compile(r"^(.*?)(\.l)(\.\d+)?$"), ".l", ".r"),
    (re.compile(r"^(.*?)(\.r)(\.\d+)?$"), ".r", ".l"),
    # 后缀 _L / _R
    (re.compile(r"^(.*?)(_L)$"), "_L", "_R"),
    (re.compile(r"^(.*?)(_R)$"), "_R", "_L"),
    (re.compile(r"^(.*?)(_l)$"), "_l", "_r"),
    (re.compile(r"^(.*?)(_r)$"), "_r", "_l"),
    # 中缀 _L_ / _R_（VRM J_Bip_L_UpperArm / Mixamo / UE）
    (re.compile(r"^(.*?)(_L_)(.*)$"), "_L_", "_R_"),
    (re.compile(r"^(.*?)(_R_)(.*)$"), "_R_", "_L_"),
    # 前缀 L_ / R_
    (re.compile(r"^(L_)(.*)$"), "L_", "R_"),
    (re.compile(r"^(R_)(.*)$"), "R_", "L_"),
    # 英文 Left / Right
    (re.compile(r"^(.*?)(Left)(.*)$"), "Left", "Right"),
    (re.compile(r"^(.*?)(Right)(.*)$"), "Right", "Left"),
    (re.compile(r"^(.*?)(left)(.*)$"), "left", "right"),
    (re.compile(r"^(.*?)(right)(.*)$"), "right", "left"),
    # 中日文骨架（PMX / MMD：左ひじ <-> 右ひじ、左腕捩 <-> 右腕捩）
    (re.compile(r"^(.*?)(左)(.*)$"), "左", "右"),
    (re.compile(r"^(.*?)(右)(.*)$"), "右", "左"),
)


def mirror_bone_name(name: str, known_bones: set[str]) -> str | None:
    """若骨架中存在对应左右对称骨则返回其名称，否则返回 None。"""
    for pat, src_tok, dst_tok in _PAIR_PATTERNS:
        m = pat.match(name)
        if not m:
            continue
        groups = m.groups()
        if len(groups) == 2:
            if groups[0] == src_tok:
                cand = dst_tok + groups[1]
            else:
                cand = groups[0] + dst_tok
        else:
            cand = groups[0] + dst_tok + (groups[2] or "")
        if cand != name and cand in known_bones:
            return cand
    return None


def build_bone_mirror_map(bone_names: Sequence[str]) -> dict[int, int]:
    """构建骨骼索引到对侧镜像骨骼索引的映射表（中轴骨映射到自身）。"""
    known = set(bone_names)
    name_to_idx = {n: i for i, n in enumerate(bone_names)}
    mapping: dict[int, int] = {}
    for idx, name in enumerate(bone_names):
        partner = mirror_bone_name(name, known)
        mapping[idx] = name_to_idx[partner] if partner is not None else idx
    return mapping


@dataclass(frozen=True)
class MirrorRepairReport:
    source_vertices: int
    mirrored_vertices: int
    unmatched_vertices: int
    skipped_locked: int
    mirrored_vertex_indices: tuple[int, ...]
    bone_pairs_used: tuple[tuple[str, str], ...]
    max_match_distance_mm: float


def mirror_weights_lr(
    rest_verts: np.ndarray,
    bone_names: Sequence[str],
    original_weights: np.ndarray,
    repaired_weights: np.ndarray,
    edited_vertices: Sequence[int] | None = None,
    locked_mask: np.ndarray | None = None,
    mirror_axis: int = 0,
    center_coord: float = 0.0,
    match_tolerance_m: float = 0.005,
    eps: float = 1e-8,
) -> tuple[np.ndarray, MirrorRepairReport]:
    """将单侧修复后的局部权重无损镜像到对侧对称顶点与对称骨骼。

    严格保持行和归一化，自动跳过锁定顶点及超出匹配容差的非对称顶点。
    """
    orig = np.asarray(original_weights, dtype=np.float64)
    rep = np.asarray(repaired_weights, dtype=np.float64)
    out = rep.copy()

    if edited_vertices is None:
        src_verts = np.flatnonzero(np.any(np.abs(rep - orig) > eps, axis=1)).astype(np.int32)
    else:
        src_verts = np.unique(np.asarray(list(edited_vertices), dtype=np.int32))
        src_verts = src_verts[np.any(np.abs(rep[src_verts] - orig[src_verts]) > eps, axis=1)]

    if len(src_verts) == 0:
        return out, MirrorRepairReport(0, 0, 0, 0, (), (), 0.0)

    bone_map = build_bone_mirror_map(bone_names)
    mirrored_ids: list[int] = []
    unmatched = 0
    skipped_locked = 0
    max_dist_mm = 0.0
    used_pairs: set[tuple[str, str]] = set()

    # 在静止坐标空间中向量化查找镜像最近邻顶点
    for v_src in src_verts.tolist():
        query = rest_verts[v_src].copy()
        query[mirror_axis] = 2.0 * center_coord - query[mirror_axis]
        dists_sq = np.sum((rest_verts - query[None, :]) ** 2, axis=1)
        v_dst = int(np.argmin(dists_sq))
        dist = float(np.sqrt(dists_sq[v_dst]))

        # 跳过映射到自身的中轴顶点或超出容差的未匹配顶点
        if v_dst == v_src or dist > match_tolerance_m:
            unmatched += 1
            continue
        if locked_mask is not None and bool(locked_mask[v_dst]):
            skipped_locked += 1
            continue

        # 由源顶点修复后的权重按骨骼镜像表重建目标顶点权重行
        new_row = np.zeros(len(bone_names), dtype=np.float64)
        src_row = rep[v_src]
        for b_src in np.flatnonzero(src_row > 0.0).tolist():
            b_dst = bone_map[b_src]
            new_row[b_dst] += src_row[b_src]
            if b_src != b_dst:
                used_pairs.add((bone_names[b_src], bone_names[b_dst]))

        total = float(new_row.sum())
        if total > 1e-12:
            new_row /= total
            out[v_dst] = new_row
            mirrored_ids.append(v_dst)
            max_dist_mm = max(max_dist_mm, dist * 1000.0)

    return out, MirrorRepairReport(
        source_vertices=int(len(src_verts)),
        mirrored_vertices=len(mirrored_ids),
        unmatched_vertices=unmatched,
        skipped_locked=skipped_locked,
        mirrored_vertex_indices=tuple(sorted(set(mirrored_ids))),
        bone_pairs_used=tuple(sorted(used_pairs)),
        max_match_distance_mm=max_dist_mm,
    )
