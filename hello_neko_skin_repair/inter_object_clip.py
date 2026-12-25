"""双网格跨物体穿模检测器（外层衣物 vs 内层身体/碰撞体）。

支持任意共用骨架的外层蒙皮网格（裙装、袖子、护甲、丝袜）与内层碰撞体网格（素体、内衬），
全程零骨骼名硬编码：在静止姿态下通过有符号距离自动筛选被衣物覆盖的身体监控顶点，
精准测量毫米级穿透深度，并统计顶穿衣物的身体主导骨骼用于求解器智能借骨。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .scene_adapter import RigAssetSnapshot
from .simplex_skin import full_lbs_skin

try:
    from mathutils.bvhtree import BVHTree as _BlenderBVHTree
except ImportError:
    _BlenderBVHTree = None


def compute_triangle_and_vertex_normals(
    verts: np.ndarray,
    triangles: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """计算单位三角面法线 (T, 3) 与面积加权单位顶点法线 (V, 3)。"""
    tri_pts = verts[triangles]
    e1 = tri_pts[:, 1] - tri_pts[:, 0]
    e2 = tri_pts[:, 2] - tri_pts[:, 0]
    cross = np.cross(e1, e2)
    lengths = np.linalg.norm(cross, axis=1, keepdims=True)
    tri_normals = cross / np.maximum(lengths, 1e-12)

    v_normals = np.zeros_like(verts, dtype=np.float64)
    np.add.at(v_normals, triangles[:, 0], cross)
    np.add.at(v_normals, triangles[:, 1], cross)
    np.add.at(v_normals, triangles[:, 2], cross)
    v_len = np.linalg.norm(v_normals, axis=1, keepdims=True)
    v_normals = v_normals / np.maximum(v_len, 1e-12)
    return tri_normals, v_normals


def _closest_point_on_triangles_numpy(
    points: np.ndarray,
    tri_verts: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """纯 NumPy 三角面最近点查询（无 Blender BVHTree 时的回退实现）。"""
    n_pts = len(points)
    n_tris = len(tri_verts)
    if n_pts == 0 or n_tris == 0:
        return (
            np.empty((0, 3), dtype=np.float64),
            np.empty(0, dtype=np.int32),
            np.empty(0, dtype=np.float64),
        )

    centroids = tri_verts.mean(axis=1)  # (T, 3)
    k_cand = min(n_tris, 24)
    hit_pts = np.empty((n_pts, 3), dtype=np.float64)
    hit_faces = np.empty(n_pts, dtype=np.int32)
    hit_dists = np.empty(n_pts, dtype=np.float64)

    a_all = tri_verts[:, 0]
    b_all = tri_verts[:, 1]
    c_all = tri_verts[:, 2]
    ab_all = b_all - a_all
    ac_all = c_all - a_all

    for i in range(n_pts):
        p = points[i]
        d2 = np.sum((centroids - p[None, :]) ** 2, axis=1)
        if k_cand < n_tris:
            cand = np.argpartition(d2, k_cand)[:k_cand]
        else:
            cand = np.arange(n_tris, dtype=np.int32)

        best_d2 = float("inf")
        best_pt = a_all[cand[0]]
        best_f = int(cand[0])
        for f in cand.tolist():
            a, b, c = a_all[f], b_all[f], c_all[f]
            ab, ac = ab_all[f], ac_all[f]
            ap = p - a
            d1 = float(np.dot(ab, ap))
            d2_v = float(np.dot(ac, ap))
            if d1 <= 0.0 and d2_v <= 0.0:
                q = a
            else:
                bp = p - b
                d3 = float(np.dot(ab, bp))
                d4 = float(np.dot(ac, bp))
                if d3 >= 0.0 and d4 <= d3:
                    q = b
                else:
                    vc = d1 * d4 - d3 * d2_v
                    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
                        v = d1 / max(d1 - d3, 1e-18)
                        q = a + v * ab
                    else:
                        cp = p - c
                        d5 = float(np.dot(ab, cp))
                        d6 = float(np.dot(ac, cp))
                        if d6 >= 0.0 and d5 <= d6:
                            q = c
                        else:
                            vb = d5 * d2_v - d1 * d6
                            if vb <= 0.0 and d2_v >= 0.0 and d6 <= 0.0:
                                w = d2_v / max(d2_v - d6, 1e-18)
                                q = a + w * ac
                            else:
                                va = d3 * d6 - d5 * d4
                                if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
                                    w = (d4 - d3) / max((d4 - d3) + (d5 - d6), 1e-18)
                                    q = b + w * (c - b)
                                else:
                                    denom = 1.0 / max(va + vb + vc, 1e-18)
                                    v = vb * denom
                                    w = vc * denom
                                    q = a + ab * v + ac * w
            cur_d2 = float(np.dot(p - q, p - q))
            if cur_d2 < best_d2:
                best_d2 = cur_d2
                best_pt = q
                best_f = f
        hit_pts[i] = best_pt
        hit_faces[i] = best_f
        hit_dists[i] = float(np.sqrt(best_d2))
    return hit_pts, hit_faces, hit_dists


def _nearest_on_surface(
    query_points: np.ndarray,
    surf_verts: np.ndarray,
    surf_tris: np.ndarray,
    max_distance: float,
    prefer_bvh: bool = True,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """批量查询各测试点在目标曲面上的最近点、法线、面片索引与距离。"""
    if len(query_points) == 0 or len(surf_tris) == 0:
        empty_i = np.empty(0, dtype=np.int32)
        empty_3 = np.empty((0, 3), dtype=np.float64)
        empty_1 = np.empty(0, dtype=np.float64)
        return empty_i, empty_3, empty_3, empty_i, empty_1

    if prefer_bvh and _BlenderBVHTree is not None:
        bvh = _BlenderBVHTree.FromPolygons(
            surf_verts.tolist(), surf_tris.tolist(), all_triangles=True, epsilon=0.0
        )
        valid_ids = []
        hit_pts = []
        hit_norms = []
        hit_faces = []
        hit_dists = []
        for idx, pt in enumerate(query_points.tolist()):
            loc, norm, face_idx, dist = bvh.find_nearest(pt, max_distance)
            if face_idx is not None:
                valid_ids.append(idx)
                hit_pts.append((loc[0], loc[1], loc[2]))
                hit_norms.append((norm[0], norm[1], norm[2]))
                hit_faces.append(int(face_idx))
                hit_dists.append(float(dist))
        if not valid_ids:
            empty_i = np.empty(0, dtype=np.int32)
            empty_3 = np.empty((0, 3), dtype=np.float64)
            empty_1 = np.empty(0, dtype=np.float64)
            return empty_i, empty_3, empty_3, empty_i, empty_1
        return (
            np.asarray(valid_ids, dtype=np.int32),
            np.asarray(hit_pts, dtype=np.float64),
            np.asarray(hit_norms, dtype=np.float64),
            np.asarray(hit_faces, dtype=np.int32),
            np.asarray(hit_dists, dtype=np.float64),
        )

    tri_pts = surf_verts[surf_tris]
    tri_norms, _ = compute_triangle_and_vertex_normals(surf_verts, surf_tris)
    pts, faces, dists = _closest_point_on_triangles_numpy(query_points, tri_pts)
    mask = dists <= max_distance
    valid_ids = np.flatnonzero(mask).astype(np.int32)
    return valid_ids, pts[mask], tri_norms[faces[mask]], faces[mask], dists[mask]


def select_covered_collider_verts(
    garment_rest: np.ndarray,
    garment_tris: np.ndarray,
    collider_rest: np.ndarray,
    collider_tris: np.ndarray,
    cover_max_dist: float = 0.08,
    min_normal_dot: float = 0.15,
    rest_inside_tol: float = 0.002,
    prefer_bvh: bool = True,
) -> np.ndarray:
    """在静止姿态下自动筛选位于衣物覆盖内侧的身体监控顶点。

    自动排除头、手、脚等裸露在外的皮肤区域，全程无需任何骨骼名称硬编码。
    """
    _, col_v_norms = compute_triangle_and_vertex_normals(collider_rest, collider_tris)
    valid_ids, hit_pts, hit_norms, _, _ = _nearest_on_surface(
        collider_rest, garment_rest, garment_tris, max_distance=cover_max_dist, prefer_bvh=prefer_bvh
    )
    if len(valid_ids) == 0:
        return np.empty(0, dtype=np.int32)

    ndot = np.sum(col_v_norms[valid_ids] * hit_norms, axis=1)
    signed = np.sum((collider_rest[valid_ids] - hit_pts) * hit_norms, axis=1)
    # 仅保留位于衣物内侧（或极近贴合）且外法线方向一致的身体顶点
    keep = (ndot >= min_normal_dot) & (signed <= rest_inside_tol)
    return valid_ids[keep].astype(np.int32)


@dataclass(frozen=True)
class ClipContact:
    collider_vert: int
    garment_face: int
    depth_mm: float
    collider_pos: np.ndarray
    collider_normal: np.ndarray
    garment_pos: np.ndarray
    garment_normal: np.ndarray


@dataclass
class InterObjectPoseReport:
    pose_index: int
    label: str
    frame: int | None
    contacts: list[ClipContact]
    clipping_count: int
    max_penetration_mm: float
    mean_penetration_mm: float
    seed_garment_verts: list[int]
    seed_garment_faces: list[int]
    penetrating_bone_scores: dict[int, float]


@dataclass
class InterObjectDiagnosisReport:
    monitored_collider_verts: np.ndarray
    per_pose: list[InterObjectPoseReport]
    bad_pose_indices: list[int]
    total_clipping_contacts: int
    worst_penetration_mm: float
    all_seed_garment_verts: np.ndarray
    all_seed_garment_faces: np.ndarray
    penetrating_bones_ranked: list[int]


def measure_inter_object_clipping(
    garment_verts: np.ndarray,
    garment_tris: np.ndarray,
    collider_verts: np.ndarray,
    collider_tris: np.ndarray,
    monitored_collider_verts: np.ndarray,
    collider_weights: np.ndarray | None = None,
    penetration_margin_m: float = 0.0008,
    max_penetration_m: float = 0.045,
    min_normal_dot: float = 0.25,
    prefer_bvh: bool = True,
    pose_index: int = 0,
    label: str = "",
    frame: int | None = None,
) -> InterObjectPoseReport:
    """测量单帧姿态下穿出衣物外表面的身体顶点与毫米级穿透深度。"""
    if len(monitored_collider_verts) == 0:
        return InterObjectPoseReport(
            pose_index=pose_index,
            label=label,
            frame=frame,
            contacts=[],
            clipping_count=0,
            max_penetration_mm=0.0,
            mean_penetration_mm=0.0,
            seed_garment_verts=[],
            seed_garment_faces=[],
            penetrating_bone_scores={},
        )

    _, col_v_norms = compute_triangle_and_vertex_normals(collider_verts, collider_tris)
    query_pts = collider_verts[monitored_collider_verts]
    valid_local, hit_pts, hit_norms, hit_faces, hit_dists = _nearest_on_surface(
        query_pts,
        garment_verts,
        garment_tris,
        max_distance=max_penetration_m,
        prefer_bvh=prefer_bvh,
    )

    contacts: list[ClipContact] = []
    seed_verts_set: set[int] = set()
    seed_faces_set: set[int] = set()
    bone_scores: dict[int, float] = {}

    if len(valid_local) > 0:
        c_ids = monitored_collider_verts[valid_local]
        c_pts = collider_verts[c_ids]
        c_norms = col_v_norms[c_ids]
        signed = np.sum((c_pts - hit_pts) * hit_norms, axis=1)
        ndot = np.sum(c_norms * hit_norms, axis=1)
        # 符号翻正且与身体外法线同向（严格排除双层衣服内衬背面的假阳性）
        pen_mask = (signed > penetration_margin_m) & (ndot >= min_normal_dot) & (hit_dists <= max_penetration_m)
        for k in np.flatnonzero(pen_mask).tolist():
            depth_mm = float(signed[k] * 1000.0)
            c_vert = int(c_ids[k])
            g_face = int(hit_faces[k])
            contacts.append(
                ClipContact(
                    collider_vert=c_vert,
                    garment_face=g_face,
                    depth_mm=depth_mm,
                    collider_pos=c_pts[k].copy(),
                    collider_normal=c_norms[k].copy(),
                    garment_pos=hit_pts[k].copy(),
                    garment_normal=hit_norms[k].copy(),
                )
            )
            seed_faces_set.add(g_face)
            for gv in garment_tris[g_face].tolist():
                seed_verts_set.add(int(gv))
            if collider_weights is not None:
                row = collider_weights[c_vert]
                for b_idx in np.flatnonzero(row > 0.05).tolist():
                    bone_scores[b_idx] = bone_scores.get(b_idx, 0.0) + float(row[b_idx]) * depth_mm

    depths = [c.depth_mm for c in contacts]
    return InterObjectPoseReport(
        pose_index=pose_index,
        label=label,
        frame=frame,
        contacts=contacts,
        clipping_count=len(contacts),
        max_penetration_mm=float(max(depths)) if depths else 0.0,
        mean_penetration_mm=float(np.mean(depths)) if depths else 0.0,
        seed_garment_verts=sorted(seed_verts_set),
        seed_garment_faces=sorted(seed_faces_set),
        penetrating_bone_scores=bone_scores,
    )


def diagnose_inter_object_poses(
    garment_snapshot: RigAssetSnapshot,
    collider_snapshot: RigAssetSnapshot,
    cover_max_dist: float = 0.08,
    penetration_margin_m: float = 0.0008,
    prefer_bvh: bool = True,
) -> InterObjectDiagnosisReport:
    """扫描快照中全部采样姿态的跨物体（身体穿出衣物）穿透情况。"""
    monitored = select_covered_collider_verts(
        garment_snapshot.rest_verts,
        garment_snapshot.triangles,
        collider_snapshot.rest_verts,
        collider_snapshot.triangles,
        cover_max_dist=cover_max_dist,
        prefer_bvh=prefer_bvh,
    )

    per_pose: list[InterObjectPoseReport] = []
    bad_poses: list[int] = []
    total_contacts = 0
    worst_mm = 0.0
    all_seed_v: set[int] = set()
    all_seed_f: set[int] = set()
    agg_bones: dict[int, float] = {}

    n_poses = garment_snapshot.pose_channels.shape[0]
    for p_idx in range(n_poses):
        g_verts = full_lbs_skin(
            garment_snapshot.rest_verts,
            garment_snapshot.weights,
            garment_snapshot.pose_channels[p_idx],
            preserve_volume=garment_snapshot.preserve_volume,
        )
        c_verts = full_lbs_skin(
            collider_snapshot.rest_verts,
            collider_snapshot.weights,
            collider_snapshot.pose_channels[p_idx],
            preserve_volume=collider_snapshot.preserve_volume,
        )
        rep = measure_inter_object_clipping(
            g_verts,
            garment_snapshot.triangles,
            c_verts,
            collider_snapshot.triangles,
            monitored,
            collider_weights=collider_snapshot.weights,
            penetration_margin_m=penetration_margin_m,
            prefer_bvh=prefer_bvh,
            pose_index=p_idx,
            label=garment_snapshot.pose_labels[p_idx],
            frame=garment_snapshot.pose_frames[p_idx],
        )
        per_pose.append(rep)
        if rep.clipping_count > 0:
            bad_poses.append(p_idx)
            total_contacts += rep.clipping_count
            worst_mm = max(worst_mm, rep.max_penetration_mm)
            all_seed_v.update(rep.seed_garment_verts)
            all_seed_f.update(rep.seed_garment_faces)
            for b_idx, sc in rep.penetrating_bone_scores.items():
                agg_bones[b_idx] = agg_bones.get(b_idx, 0.0) + sc

    ranked_bones = [b for b, _ in sorted(agg_bones.items(), key=lambda kv: -kv[1])]
    return InterObjectDiagnosisReport(
        monitored_collider_verts=monitored,
        per_pose=per_pose,
        bad_pose_indices=bad_poses,
        total_clipping_contacts=total_contacts,
        worst_penetration_mm=worst_mm,
        all_seed_garment_verts=np.asarray(sorted(all_seed_v), dtype=np.int32),
        all_seed_garment_faces=np.asarray(sorted(all_seed_f), dtype=np.int32),
        penetrating_bones_ranked=ranked_bones,
    )


class InterObjectCollisionContext:
    """求解循环内部专用的局部跨物体穿透快速评估上下文。"""

    def __init__(
        self,
        garment_triangles: np.ndarray,
        focus_faces: Sequence[int],
        collider_snapshot: RigAssetSnapshot,
        monitored_collider_verts: np.ndarray,
        penetration_margin_m: float = 0.0008,
        max_penetration_m: float = 0.045,
        min_normal_dot: float = 0.25,
        prefer_bvh: bool = True,
    ):
        self.focus_faces = np.unique(np.asarray(focus_faces, dtype=np.int32))
        self.focus_tris = garment_triangles[self.focus_faces]
        self.penetration_margin_m = float(penetration_margin_m)
        self.max_penetration_m = float(max_penetration_m)
        self.min_normal_dot = float(min_normal_dot)
        self.prefer_bvh = prefer_bvh

        n_poses = collider_snapshot.pose_channels.shape[0]
        self.collider_pose_pts: list[np.ndarray] = []
        self.collider_pose_norms: list[np.ndarray] = []

        # 预计算每帧变形后的监控身体顶点与法线
        for p_idx in range(n_poses):
            c_verts = full_lbs_skin(
                collider_snapshot.rest_verts,
                collider_snapshot.weights,
                collider_snapshot.pose_channels[p_idx],
                preserve_volume=collider_snapshot.preserve_volume,
            )
            _, c_norms = compute_triangle_and_vertex_normals(c_verts, collider_snapshot.triangles)
            self.collider_pose_pts.append(c_verts[monitored_collider_verts])
            self.collider_pose_norms.append(c_norms[monitored_collider_verts])

    def evaluate_pose(self, pose_idx: int, garment_verts: np.ndarray) -> tuple[int, float, float]:
        """评估指定姿态下局部衣物区域的穿出顶点数、最大穿透深度(mm)与总穿透深度(mm)。"""
        if len(self.focus_tris) == 0:
            return 0, 0.0, 0.0
        c_pts = self.collider_pose_pts[pose_idx]
        c_norms = self.collider_pose_norms[pose_idx]
        if len(c_pts) == 0:
            return 0, 0.0, 0.0

        # 先用局部关注面片包围盒做快速 AABB 粗筛，大幅提速
        f_verts = garment_verts[self.focus_tris]
        box_min = f_verts.min(axis=(0, 1)) - self.max_penetration_m
        box_max = f_verts.max(axis=(0, 1)) + self.max_penetration_m
        in_box = np.all((c_pts >= box_min[None, :]) & (c_pts <= box_max[None, :]), axis=1)
        if not np.any(in_box):
            return 0, 0.0, 0.0

        sub_pts = c_pts[in_box]
        sub_norms = c_norms[in_box]

        # 压缩顶点索引以便仅针对局部关注面片极速构建轻量 BVH
        uniq_v, inv_tris = np.unique(self.focus_tris.ravel(), return_inverse=True)
        local_verts = garment_verts[uniq_v]
        local_tris = inv_tris.reshape(-1, 3).astype(np.int32)

        valid_local, hit_pts, hit_norms, _, hit_dists = _nearest_on_surface(
            sub_pts,
            local_verts,
            local_tris,
            max_distance=self.max_penetration_m,
            prefer_bvh=self.prefer_bvh,
        )
        if len(valid_local) == 0:
            return 0, 0.0, 0.0

        signed = np.sum((sub_pts[valid_local] - hit_pts) * hit_norms, axis=1)
        ndot = np.sum(sub_norms[valid_local] * hit_norms, axis=1)
        pen = (signed > self.penetration_margin_m) & (ndot >= self.min_normal_dot) & (hit_dists <= self.max_penetration_m)
        if not np.any(pen):
            return 0, 0.0, 0.0

        depths_mm = signed[pen] * 1000.0
        return int(len(depths_mm)), float(depths_mm.max()), float(depths_mm.sum())
