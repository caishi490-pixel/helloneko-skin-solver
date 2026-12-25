"""解剖级环线拓扑审计器与真实皮肤截面轮廓环提取器（支柱 3）。

核心功能：
1. 定量审计任意网格的四边面纯度、奇异极点密度（valence != 4 及 6+ 星形极点）
   与关节局部边流正交对齐度（cos(4θ) 指标）。
2. 真·皮肤截面轮廓环提取（彻底废除“套在骨头上的 24 边形假圆圈呼啦圈”）：
   用关节法向平面与角色真实三角网格做精确平面-三角面求交，将交线段按空间端点拓扑缝合
   为闭合轮廓环，筛选包裹当前关节的真实皮肤截环，按等弧长平滑重采样并外偏 1.5mm，
   生成紧贴真实肢体非圆截面（扁手臂、宽肩部、衣袖轮廓）的 3D 解剖引导环线。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

try:
    import bpy
except ImportError:
    bpy = None


@dataclass(frozen=True)
class JointLoopScore:
    bone_name: str
    local_verts: int
    local_quad_ratio: float
    pole_ratio_pct: float        # 内部顶点中非 4 价奇异极点的占比（%）
    high_pole_count: int         # 6 价及以上星形极点数（弯曲时极易捏皱）
    flow_alignment_score: float  # 0..100 分（100 表示所有边严格平行或垂直于骨轴）


@dataclass(frozen=True)
class AnatomicalTopologyReport:
    mesh_name: str
    vertex_count: int
    polygon_count: int
    quad_ratio: float
    tri_ratio: float
    ngon_ratio: float
    valence_3_poles: int
    valence_5_poles: int
    valence_6plus_poles: int
    pole_pct: float
    overall_animation_score: float
    joint_scores: list[JointLoopScore]
    recommendations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_edge_flow_alignment_score(
    verts: np.ndarray,
    edges: np.ndarray,
    bone_axis: np.ndarray,
) -> float:
    """度量网格边与骨骼主轴的平行/正交对齐程度（0..100 分）。

    理想四边面关节环的边与骨轴夹角为 0°（纵向流线）或 90°（弯曲折痕环），此时 cos(4θ) = +1；
    45° 乱斜三角网对应 cos(4θ) = -1。
    """
    if len(edges) == 0:
        return 0.0
    axis = np.asarray(bone_axis, dtype=np.float64)
    a_len = float(np.linalg.norm(axis))
    if a_len < 1e-8:
        return 0.0
    axis = axis / a_len

    e_vecs = verts[edges[:, 1]] - verts[edges[:, 0]]
    e_lens = np.linalg.norm(e_vecs, axis=1)
    valid = e_lens > 1e-8
    if not np.any(valid):
        return 0.0
    unit_e = e_vecs[valid] / e_lens[valid, None]
    cos_t = np.clip(np.abs(unit_e @ axis), 0.0, 1.0)
    cos2 = cos_t * cos_t
    cos4 = 8.0 * cos2 * cos2 - 8.0 * cos2 + 1.0
    score_01 = float(np.mean(0.5 * (cos4 + 1.0)))
    return round(score_01 * 100.0, 2)


def extract_mesh_plane_contour_loops(
    verts: np.ndarray,
    triangles: np.ndarray,
    plane_origin: np.ndarray,
    plane_normal: np.ndarray,
    max_radius: float,
    resample_points: int = 32,
    outward_offset: float = 0.0015,
) -> list[np.ndarray]:
    """用平面精确切割真实三角网格，缝合交线段并按等弧长重采样，提取真实肢体截面轮廓环。"""
    v_arr = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int32)
    origin = np.asarray(plane_origin, dtype=np.float64)
    normal = np.asarray(plane_normal, dtype=np.float64)
    n_len = float(np.linalg.norm(normal))
    if n_len < 1e-8 or len(tris) == 0:
        return []
    normal = normal / n_len

    # 1) 向量化求所有顶点到截平面的有符号距离，加入极小微扰避免截平面恰好重合在网格顶点环上（Simulation of Simplicity）
    sd = (v_arr - origin[None, :]) @ normal
    sd_tri = sd[tris]  # (T, 3)
    straddle = (sd_tri.min(axis=1) < 0.0) & (sd_tri.max(axis=1) > 0.0)
    if not np.any(straddle):
        eps_nudge = max(float(max_radius) * 1e-4, 1e-5)
        sd = sd - eps_nudge
        sd_tri = sd[tris]
        straddle = (sd_tri.min(axis=1) < 0.0) & (sd_tri.max(axis=1) > 0.0)
    if not np.any(straddle):
        return []

    cand_ids = np.flatnonzero(straddle)
    # 距离关节中心过远的截面（如另一侧手臂或躯干）直接剔除
    tri_centers = v_arr[tris[cand_ids]].mean(axis=1)
    rel = tri_centers - origin[None, :]
    radial = np.linalg.norm(rel - (rel @ normal)[:, None] * normal[None, :], axis=1)
    cand_ids = cand_ids[radial <= float(max_radius)]
    if len(cand_ids) == 0:
        return []

    # 2) 对每个跨越平面的三角形求精确交线段 (p_a, p_b)
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for t_id in cand_ids.tolist():
        tri = tris[t_id]
        pts: list[np.ndarray] = []
        for k in range(3):
            ia, ib = int(tri[k]), int(tri[(k + 1) % 3])
            da, db = float(sd[ia]), float(sd[ib])
            if (da < 0.0 and db > 0.0) or (db < 0.0 and da > 0.0):
                t = da / (da - db)
                pts.append((1.0 - t) * v_arr[ia] + t * v_arr[ib])
            elif abs(da) <= 1e-10:
                pts.append(v_arr[ia].copy())
        if len(pts) >= 2:
            pa, pb = pts[0], pts[1]
            if float(np.linalg.norm(pb - pa)) > 1e-7:
                segments.append((pa, pb))

    if len(segments) < 3:
        return []

    # 3) 按空间量化端点缝合交线段为有序多边形折线/闭合环
    quant_eps = max(float(max_radius) * 1e-4, 1e-5)

    def _qkey(p: np.ndarray) -> tuple[int, int, int]:
        q = np.rint(p / quant_eps).astype(np.int64)
        return (int(q[0]), int(q[1]), int(q[2]))

    node_pts: dict[tuple[int, int, int], np.ndarray] = {}
    adj: dict[tuple[int, int, int], list[tuple[tuple[int, int, int], int]]] = {}
    for s_idx, (pa, pb) in enumerate(segments):
        ka, kb = _qkey(pa), _qkey(pb)
        if ka == kb:
            continue
        node_pts.setdefault(ka, pa)
        node_pts.setdefault(kb, pb)
        adj.setdefault(ka, []).append((kb, s_idx))
        adj.setdefault(kb, []).append((ka, s_idx))

    used_seg: set[int] = set()
    raw_loops: list[np.ndarray] = []
    for start_node in list(adj.keys()):
        for nb_node, seg_id in adj[start_node]:
            if seg_id in used_seg:
                continue
            chain = [start_node, nb_node]
            used_seg.add(seg_id)
            cur = nb_node
            while True:
                advanced = False
                for nxt, n_seg in adj.get(cur, ()):
                    if n_seg in used_seg:
                        continue
                    used_seg.add(n_seg)
                    chain.append(nxt)
                    cur = nxt
                    advanced = True
                    break
                if not advanced or cur == start_node:
                    break
            if len(chain) >= 4:
                coords = np.asarray([node_pts[k] for k in chain], dtype=np.float64)
                raw_loops.append(coords)

    if not raw_loops:
        return []

    # 4) 按距离关节中心最近原则排序，并对每条轮廓做等弧长均匀重采样与微距外偏
    def _loop_dist(lp: np.ndarray) -> float:
        return float(np.linalg.norm(lp.mean(axis=0) - origin))

    raw_loops.sort(key=_loop_dist)
    out_loops: list[np.ndarray] = []
    n_resamp = max(12, int(resample_points))
    for lp in raw_loops[:2]:
        # 计算累计弧长并均匀重采样
        diffs = np.diff(lp, axis=0)
        seg_lens = np.linalg.norm(diffs, axis=1)
        total_len = float(seg_lens.sum())
        if total_len < 1e-4:
            continue
        cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
        targets = np.linspace(0.0, total_len, n_resamp, endpoint=False)
        resamp = np.empty((n_resamp, 3), dtype=np.float64)
        for i, s_val in enumerate(targets.tolist()):
            j = int(np.searchsorted(cum, s_val, side="right")) - 1
            j = max(0, min(j, len(lp) - 2))
            denom = max(float(cum[j + 1] - cum[j]), 1e-12)
            alpha = (s_val - float(cum[j])) / denom
            resamp[i] = (1.0 - alpha) * lp[j] + alpha * lp[j + 1]

        # 沿截面径向轻度外偏，使 3D 引导曲线清晰浮贴于皮肤表面外侧 1.5mm
        if outward_offset > 0.0:
            c_lp = resamp.mean(axis=0)
            rad_v = resamp - c_lp[None, :]
            rad_v -= (rad_v @ normal)[:, None] * normal[None, :]
            rad_v /= np.maximum(np.linalg.norm(rad_v, axis=1, keepdims=True), 1e-8)
            resamp = resamp + rad_v * float(outward_offset)
        out_loops.append(resamp)

    return out_loops


def audit_mesh_topology_arrays(
    verts: np.ndarray,
    polygons: Sequence[Sequence[int]],
    mesh_name: str = "Mesh",
    joint_specs: Sequence[tuple[str, np.ndarray, np.ndarray, float]] | None = None,
) -> AnatomicalTopologyReport:
    """纯 NumPy 实现的拓扑质量与解剖环线审计。"""
    n_verts = len(verts)
    n_polys = len(polygons)
    if n_polys == 0 or n_verts == 0:
        return AnatomicalTopologyReport(
            mesh_name, n_verts, n_polys, 0.0, 0.0, 0.0, 0, 0, 0, 0.0, 0.0, [], ["空网格。"]
        )

    quads = sum(1 for p in polygons if len(p) == 4)
    tris = sum(1 for p in polygons if len(p) == 3)
    ngons = n_polys - quads - tris
    quad_ratio = quads / float(n_polys)
    tri_ratio = tris / float(n_polys)
    ngon_ratio = ngons / float(n_polys)

    edge_face_count: dict[tuple[int, int], int] = {}
    for poly in polygons:
        m = len(poly)
        for i in range(m):
            a, b = int(poly[i]), int(poly[(i + 1) % m])
            key = (a, b) if a < b else (b, a)
            edge_face_count[key] = edge_face_count.get(key, 0) + 1

    valence = np.zeros(n_verts, dtype=np.int32)
    boundary = np.zeros(n_verts, dtype=bool)
    edge_list = []
    for (a, b), fcnt in edge_face_count.items():
        valence[a] += 1
        valence[b] += 1
        edge_list.append((a, b))
        if fcnt == 1:
            boundary[a] = True
            boundary[b] = True

    interior = (~boundary) & (valence > 0)
    n_int = int(np.count_nonzero(interior))
    v3 = int(np.count_nonzero(interior & (valence == 3)))
    v5 = int(np.count_nonzero(interior & (valence == 5)))
    v6p = int(np.count_nonzero(interior & (valence >= 6)))
    poles_total = int(np.count_nonzero(interior & (valence != 4)))
    pole_pct = round(100.0 * poles_total / float(max(n_int, 1)), 2)

    edges_arr = np.asarray(edge_list, dtype=np.int32) if edge_list else np.empty((0, 2), dtype=np.int32)

    joint_scores: list[JointLoopScore] = []
    if joint_specs:
        poly_is_quad = np.array([len(p) == 4 for p in polygons], dtype=bool)
        for bname, center, axis, radius in joint_specs:
            dists = np.linalg.norm(verts - center[None, :], axis=1)
            in_r = dists <= float(radius)
            n_loc = int(np.count_nonzero(in_r))
            if n_loc < 4:
                continue
            loc_int = in_r & interior
            loc_poles = int(np.count_nonzero(loc_int & (valence != 4)))
            loc_v6 = int(np.count_nonzero(loc_int & (valence >= 6)))
            loc_pole_pct = round(100.0 * loc_poles / float(max(int(np.count_nonzero(loc_int)), 1)), 2)

            loc_edges = edges_arr[in_r[edges_arr[:, 0]] & in_r[edges_arr[:, 1]]] if len(edges_arr) else edges_arr
            align = compute_edge_flow_alignment_score(verts, loc_edges, axis)

            loc_poly_ids = [idx for idx, p in enumerate(polygons) if any(in_r[v] for v in p)]
            loc_q = float(np.mean(poly_is_quad[loc_poly_ids])) if loc_poly_ids else 0.0

            joint_scores.append(
                JointLoopScore(
                    bone_name=bname,
                    local_verts=n_loc,
                    local_quad_ratio=round(loc_q, 4),
                    pole_ratio_pct=loc_pole_pct,
                    high_pole_count=loc_v6,
                    flow_alignment_score=align,
                )
            )

    quad_score = quad_ratio * 45.0
    pole_score = max(0.0, 1.0 - pole_pct / 35.0) * 25.0
    flow_score = (
        float(np.mean([j.flow_alignment_score for j in joint_scores])) * 0.30
        if joint_scores
        else (quad_ratio * 30.0)
    )
    overall = round(min(100.0, quad_score + pole_score + flow_score), 2)

    recs: list[str] = []
    if quad_ratio < 0.70:
        recs.append(f"四边面比例偏低（{quad_ratio * 100:.1f}% < 70%），建议先用真实母版包裹或重拓扑再做表情与关节弯曲。")
    if v6p > max(5, int(n_verts * 0.01)):
        recs.append(f"检测到 {v6p} 处 6+ 价星形极点，建议远离关节弯曲折痕带。")
    for js in joint_scores:
        if js.flow_alignment_score < 58.0 or js.high_pole_count > 3:
            recs.append(
                f"关节 '{js.bone_name}' 边流对齐度偏弱（{js.flow_alignment_score:.1f}/100）或存在 {js.high_pole_count} 处星形极点，建议用泊松等值线减压环补足。"
            )
    if not recs:
        recs.append("网格拓扑通过动画级四边面纯度与关节边流基线审计。")

    return AnatomicalTopologyReport(
        mesh_name=mesh_name,
        vertex_count=n_verts,
        polygon_count=n_polys,
        quad_ratio=round(quad_ratio, 4),
        tri_ratio=round(tri_ratio, 4),
        ngon_ratio=round(ngon_ratio, 4),
        valence_3_poles=v3,
        valence_5_poles=v5,
        valence_6plus_poles=v6p,
        pole_pct=pole_pct,
        overall_animation_score=overall,
        joint_scores=joint_scores,
        recommendations=recs,
    )


def audit_anatomical_topology_in_blender(mesh_obj) -> AnatomicalTopologyReport:
    """直接在 Blender 网格（含可选骨架）上运行解剖级环线与极点审计。"""
    if bpy is None:
        raise RuntimeError("audit_anatomical_topology_in_blender requires Blender (bpy).")
    mesh = mesh_obj.data
    n_verts = len(mesh.vertices)
    raw_co = np.empty(n_verts * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", raw_co)
    mat_w = np.asarray(mesh_obj.matrix_world, dtype=np.float64)
    verts = raw_co.reshape(n_verts, 3).astype(np.float64) @ mat_w[:3, :3].T + mat_w[:3, 3]
    polygons = [list(p.vertices) for p in mesh.polygons]

    joint_specs: list[tuple[str, np.ndarray, np.ndarray, float]] = []
    arm_mod = next((m for m in mesh_obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
    if arm_mod is not None:
        arm_obj = arm_mod.object
        arm_w = np.asarray(arm_obj.matrix_world, dtype=np.float64)
        key_terms = (
            "upperarm", "lowerarm", "shoulder", "upperleg", "lowerleg", "elbow", "knee",
            "腕", "ひじ", "肩", "足", "ひざ", "head", "頭",
        )
        for bone in arm_obj.data.bones:
            if not bone.use_deform:
                continue
            low = bone.name.lower()
            if not any(k in low for k in key_terms):
                continue
            head = (arm_w[:3, :3] @ np.asarray(bone.head_local, dtype=np.float64)) + arm_w[:3, 3]
            tail = (arm_w[:3, :3] @ np.asarray(bone.tail_local, dtype=np.float64)) + arm_w[:3, 3]
            axis = tail - head
            blen = float(np.linalg.norm(axis))
            if blen < 1e-4:
                continue
            joint_specs.append((bone.name, head, axis / blen, max(blen * 0.45, 0.04)))

    return audit_mesh_topology_arrays(verts, polygons, mesh_name=mesh_obj.name, joint_specs=joint_specs[:16])


def create_joint_loop_guides_in_blender(context, mesh_obj, name: str = "HNSR_Anatomical_Loop_Guides"):
    """沿角色主要变形关节平面精确切取真实皮肤轮廓环，生成贴合皮肤表面的 3D 解剖引导曲线。"""
    if bpy is None:
        raise RuntimeError("create_joint_loop_guides_in_blender requires Blender (bpy).")
    arm_mod = next((m for m in mesh_obj.modifiers if m.type == "ARMATURE" and m.object is not None), None)
    if arm_mod is None:
        raise ValueError(f"网格 '{mesh_obj.name}' 缺少 Armature 修改器，无法定位关节截面。")
    arm_obj = arm_mod.object

    existing = context.scene.objects.get(name)
    if existing is not None:
        old_d = existing.data
        bpy.data.objects.remove(existing, do_unlink=True)
        if old_d is not None and old_d.users == 0:
            bpy.data.curves.remove(old_d)

    curve_data = bpy.data.curves.new(name=f"{name}_Data", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = 0.0018

    arm_w = np.asarray(arm_obj.matrix_world, dtype=np.float64)
    mesh_w = np.asarray(mesh_obj.matrix_world, dtype=np.float64)
    mesh = mesh_obj.data
    raw_co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", raw_co)
    verts_w = raw_co.reshape(-1, 3).astype(np.float64) @ mesh_w[:3, :3].T + mesh_w[:3, 3]
    mesh.calc_loop_triangles()
    raw_tris = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", raw_tris)
    tris = raw_tris.reshape(-1, 3)

    key_terms = ("upperarm", "lowerarm", "upperleg", "lowerleg", "elbow", "knee", "腕", "ひじ", "足", "ひざ")
    rings_created = 0

    for bone in arm_obj.data.bones:
        if not bone.use_deform or not any(k in bone.name.lower() for k in key_terms):
            continue
        head = (arm_w[:3, :3] @ np.asarray(bone.head_local, dtype=np.float64)) + arm_w[:3, 3]
        tail = (arm_w[:3, :3] @ np.asarray(bone.tail_local, dtype=np.float64)) + arm_w[:3, 3]
        axis = tail - head
        blen = float(np.linalg.norm(axis))
        if blen < 0.02:
            continue
        axis /= blen

        # 用精确平面-三角面求交提取真实皮肤截面轮廓（不再画假正圆！）
        contours = extract_mesh_plane_contour_loops(
            verts_w,
            tris,
            plane_origin=head,
            plane_normal=axis,
            max_radius=max(blen * 0.80, 0.14),
            resample_points=32,
            outward_offset=0.0015,
        )
        if not contours:
            continue

        loop_pts = contours[0]
        spline = curve_data.splines.new(type="POLY")
        spline.points.add(len(loop_pts) - 1)
        spline.use_cyclic_u = True
        for i, pt in enumerate(loop_pts.tolist()):
            spline.points[i].co = (float(pt[0]), float(pt[1]), float(pt[2]), 1.0)
        rings_created += 1

    curve_obj = bpy.data.objects.new(name, curve_data)
    context.collection.objects.link(curve_obj)
    return curve_obj, rings_created
