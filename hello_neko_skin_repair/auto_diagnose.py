"""拼图 3：自动坏帧与坏区发现（Blender 原生 BVH / 精确三角面自交检测）。

彻底取代硬编码种子顶点，自动扫描非邻接自交面片（在 Blender 中优先调用 C++ BVHTree，
纯 Python 环境自动回退空间哈希），支持静止既有穿模过滤、孤岛分簇、N 环扩展与锁区排除。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

import numpy as np

from .scene_adapter import RigAssetSnapshot
from .simplex_skin import full_lbs_skin

try:
    from mathutils.bvhtree import BVHTree as _BlenderBVHTree
except ImportError:
    _BlenderBVHTree = None


def segments_cross_triangles(source: np.ndarray, destination: np.ndarray) -> np.ndarray:
    """向量化精确判定源三角形的 3 条边是否穿透目标三角形内部。"""
    if len(source) == 0:
        return np.zeros(0, dtype=bool)
    u = destination[:, 1] - destination[:, 0]
    v = destination[:, 2] - destination[:, 0]
    normals = np.cross(u, v)
    norm_sq = (normals * normals).sum(axis=1)
    valid_tri = norm_sq > 1e-24
    crossed = np.zeros(len(source), dtype=bool)

    for corner in range(3):
        point = source[:, corner]
        direction = source[:, (corner + 1) % 3] - point
        denominator = (normals * direction).sum(axis=1)
        safe = valid_tri & (np.abs(denominator) > 1e-12)
        distance = (normals * (destination[:, 0] - point)).sum(axis=1) / np.where(safe, denominator, 1.0)
        hit = point + distance[:, None] * direction
        inside = safe & (distance > 1e-7) & (distance < 1.0 - 1e-7)
        if not np.any(inside):
            continue
        for edge in range(3):
            start = destination[:, edge]
            cross = np.cross(destination[:, (edge + 1) % 3] - start, hit - start)
            inside &= (cross * normals).sum(axis=1) > 1e-7 * norm_sq
        crossed |= inside
    return crossed


def _shares_vertex(tri_a: np.ndarray, tri_b: np.ndarray) -> bool:
    a0, a1, a2 = int(tri_a[0]), int(tri_a[1]), int(tri_a[2])
    b0, b1, b2 = int(tri_b[0]), int(tri_b[1]), int(tri_b[2])
    return (
        a0 == b0 or a0 == b1 or a0 == b2
        or a1 == b0 or a1 == b1 or a1 == b2
        or a2 == b0 or a2 == b1 or a2 == b2
    )


def _rest_pair_too_close(rest_verts: np.ndarray, tri_a: np.ndarray, tri_b: np.ndarray, eps: float) -> bool:
    pa = rest_verts[tri_a]
    pb = rest_verts[tri_b]
    diff = pa[:, None, :] - pb[None, :, :]
    min_dist_sq = float(np.min(np.sum(diff * diff, axis=-1)))
    return min_dist_sq < (eps * eps)


def detect_self_intersections(
    deformed_verts: np.ndarray,
    triangles: np.ndarray,
    rest_verts: np.ndarray,
    focus_faces: Sequence[int] | None = None,
    rest_coincident_eps: float = 1e-5,
    prefer_bvh: bool = True,
    ignore_pairs: set[tuple[int, int]] | None = None,
    require_motion_eps: float = 0.0,
) -> list[tuple[int, int]]:
    """检测非邻接且静止姿态非重合的自交三角面片对。

    在 Blender 环境下调用 C++ BVHTree 实现 O(T log T) 全网格扫描，
    纯 NumPy 环境下自动回退空间哈希分桶 + 精确线段穿面检测。
    """
    n_tris = len(triangles)
    if n_tris < 2:
        return []

    if prefer_bvh and _BlenderBVHTree is not None:
        pairs = _detect_bvh(deformed_verts, triangles, rest_verts, focus_faces, rest_coincident_eps)
    else:
        pairs = _detect_numpy(deformed_verts, triangles, rest_verts, focus_faces, rest_coincident_eps)

    if ignore_pairs:
        pairs = [p for p in pairs if p not in ignore_pairs]

    if require_motion_eps > 0.0 and pairs:
        disp = np.linalg.norm(deformed_verts - rest_verts, axis=1)
        moved = disp > require_motion_eps
        pairs = [
            (i, j)
            for i, j in pairs
            if bool(np.any(moved[triangles[i]]) or np.any(moved[triangles[j]]))
        ]
    return pairs


def _detect_bvh(
    deformed_verts: np.ndarray,
    triangles: np.ndarray,
    rest_verts: np.ndarray,
    focus_faces: Sequence[int] | None,
    rest_coincident_eps: float,
) -> list[tuple[int, int]]:
    verts_list = deformed_verts.tolist()
    full_tris_list = triangles.tolist()
    full_bvh = _BlenderBVHTree.FromPolygons(verts_list, full_tris_list, all_triangles=True, epsilon=0.0)

    if focus_faces is not None:
        focus_arr = np.asarray(focus_faces, dtype=np.int32)
        if len(focus_arr) == 0:
            return []
        local_tris_list = triangles[focus_arr].tolist()
        local_bvh = _BlenderBVHTree.FromPolygons(verts_list, local_tris_list, all_triangles=True, epsilon=0.0)
        raw_overlaps = local_bvh.overlap(full_bvh)
        candidates: set[tuple[int, int]] = set()
        for li, fi in raw_overlaps:
            i = int(focus_arr[li])
            j = int(fi)
            if i == j:
                continue
            pair = (i, j) if i < j else (j, i)
            candidates.add(pair)
    else:
        raw_overlaps = full_bvh.overlap(full_bvh)
        candidates = set()
        for i, j in raw_overlaps:
            if i < j:
                candidates.add((int(i), int(j)))

    if not candidates:
        return []

    # 过滤共享顶点的相邻面片以及静止姿态下贴合重合的接缝面片
    filtered: list[tuple[int, int]] = []
    for i, j in sorted(candidates):
        ti = triangles[i]
        tj = triangles[j]
        if _shares_vertex(ti, tj):
            continue
        if rest_coincident_eps > 0.0 and _rest_pair_too_close(rest_verts, ti, tj, rest_coincident_eps):
            continue
        filtered.append((i, j))
    return filtered


def _detect_numpy(
    deformed_verts: np.ndarray,
    triangles: np.ndarray,
    rest_verts: np.ndarray,
    focus_faces: Sequence[int] | None,
    rest_coincident_eps: float,
) -> list[tuple[int, int]]:
    """纯 NumPy 空间哈希 + 精确线段穿面自交检测回退实现。"""
    tri_pts = deformed_verts[triangles]
    mins = tri_pts.min(axis=1)
    maxs = tri_pts.max(axis=1)

    if focus_faces is not None:
        query_ids = np.asarray(focus_faces, dtype=np.int32)
        if len(query_ids) == 0:
            return []
    else:
        query_ids = np.arange(len(triangles), dtype=np.int32)

    # 根据三角面中位包围盒尺寸自适应设定哈希网格边长，保证桶内稀疏
    extents = np.max(maxs - mins, axis=1)
    cell_size = float(np.median(extents[extents > 1e-8])) * 2.5 if np.any(extents > 1e-8) else 0.05
    cell_size = max(cell_size, 1e-4)

    grid: dict[tuple[int, int, int], list[int]] = {}
    min_cells = np.floor(mins / cell_size).astype(np.int32)
    max_cells = np.floor(maxs / cell_size).astype(np.int32)

    for f_idx in range(len(triangles)):
        x0, y0, z0 = min_cells[f_idx].tolist()
        x1, y1, z1 = max_cells[f_idx].tolist()
        # 限制极端巨型退化三角面跨桶数量，防止内存暴涨
        if (x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 512:
            x1, y1, z1 = x0 + 7, y0 + 7, z0 + 7
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                for cz in range(z0, z1 + 1):
                    grid.setdefault((cx, cy, cz), []).append(f_idx)

    cand_set: set[tuple[int, int]] = set()
    for qi in query_ids.tolist():
        x0, y0, z0 = min_cells[qi].tolist()
        x1, y1, z1 = max_cells[qi].tolist()
        if (x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 512:
            x1, y1, z1 = x0 + 7, y0 + 7, z0 + 7
        for cx in range(x0, x1 + 1):
            for cy in range(y0, y1 + 1):
                for cz in range(z0, z1 + 1):
                    for fi in grid.get((cx, cy, cz), ()):
                        if qi == fi:
                            continue
                        pair = (qi, fi) if qi < fi else (fi, qi)
                        cand_set.add(pair)

    if not cand_set:
        return []

    cand_arr = np.asarray(sorted(cand_set), dtype=np.int32)
    ci, cj = cand_arr[:, 0], cand_arr[:, 1]
    aabb_hit = np.all((mins[ci] <= maxs[cj]) & (mins[cj] <= maxs[ci]), axis=1)
    ci, cj = ci[aabb_hit], cj[aabb_hit]
    if len(ci) == 0:
        return []

    keep = []
    for k in range(len(ci)):
        ti = triangles[ci[k]]
        tj = triangles[cj[k]]
        if _shares_vertex(ti, tj):
            continue
        if rest_coincident_eps > 0.0 and _rest_pair_too_close(rest_verts, ti, tj, rest_coincident_eps):
            continue
        keep.append(k)
    if not keep:
        return []

    keep_arr = np.asarray(keep, dtype=np.int32)
    ci, cj = ci[keep_arr], cj[keep_arr]
    ta, tb = tri_pts[ci], tri_pts[cj]
    crossed = segments_cross_triangles(ta, tb) | segments_cross_triangles(tb, ta)
    return sorted(zip(ci[crossed].tolist(), cj[crossed].tolist()))


class LocalCollisionContext:
    """预建索引的局部关注区碰撞上下文，支持求解循环内的微秒级碰撞评估。"""

    def __init__(
        self,
        rest_verts: np.ndarray,
        triangles: np.ndarray,
        focus_faces: Sequence[int],
        rest_coincident_eps: float = 1e-5,
        excluded_pairs: set[tuple[int, int]] | None = None,
    ):
        self.focus_faces = np.unique(np.asarray(focus_faces, dtype=np.int32))
        self.focus_tris = triangles[self.focus_faces]
        n_f = len(self.focus_faces)
        if n_f < 2:
            self.pair_i = np.empty(0, dtype=np.int32)
            self.pair_j = np.empty(0, dtype=np.int32)
            return

        tri_rest = rest_verts[self.focus_tris]
        e1, e2 = np.triu_indices(n_f, 1)

        # 利用广播快速剔除共享顶点的邻接面片对
        t1 = self.focus_tris[e1]
        t2 = self.focus_tris[e2]
        shared = np.any(t1[:, :, None] == t2[:, None, :], axis=(1, 2))
        non_adj = ~shared
        e1, e2 = e1[non_adj], e2[non_adj]

        if len(e1) == 0:
            self.pair_i = np.empty(0, dtype=np.int32)
            self.pair_j = np.empty(0, dtype=np.int32)
            return

        if excluded_pairs:
            keep_exc = np.array(
                [
                    (
                        min(int(self.focus_faces[a]), int(self.focus_faces[b])),
                        max(int(self.focus_faces[a]), int(self.focus_faces[b])),
                    )
                    not in excluded_pairs
                    for a, b in zip(e1.tolist(), e2.tolist())
                ],
                dtype=bool,
            )
            e1, e2 = e1[keep_exc], e2[keep_exc]

        if len(e1) == 0:
            self.pair_i = np.empty(0, dtype=np.int32)
            self.pair_j = np.empty(0, dtype=np.int32)
            return

        if rest_coincident_eps > 0.0:
            # 分块计算静止最小顶点间距，避免大区域一次性广播导致内存峰值
            keep_mask = np.ones(len(e1), dtype=bool)
            eps_sq = rest_coincident_eps * rest_coincident_eps
            chunk = 50000
            for start in range(0, len(e1), chunk):
                sl = slice(start, min(start + chunk, len(e1)))
                diff = tri_rest[e1[sl]][:, :, None, :] - tri_rest[e2[sl]][:, None, :, :]
                min_sq = np.min(np.sum(diff * diff, axis=-1), axis=(1, 2))
                keep_mask[sl] = min_sq >= eps_sq
            e1, e2 = e1[keep_mask], e2[keep_mask]

        self.pair_i = e1.astype(np.int32)
        self.pair_j = e2.astype(np.int32)

    def collision_pairs(self, vertices: np.ndarray) -> list[tuple[int, int]]:
        if len(self.pair_i) == 0:
            return []
        tri_pts = vertices[self.focus_tris]
        mins = tri_pts.min(axis=1)
        maxs = tri_pts.max(axis=1)
        i, j = self.pair_i, self.pair_j
        possible = np.all((mins[i] <= maxs[j]) & (mins[j] <= maxs[i]), axis=1)
        if not np.any(possible):
            return []
        left, right = i[possible], j[possible]
        ta, tb = tri_pts[left], tri_pts[right]
        crossed = segments_cross_triangles(ta, tb) | segments_cross_triangles(tb, ta)
        if not np.any(crossed):
            return []
        return sorted(
            zip(
                self.focus_faces[left[crossed]].tolist(),
                self.focus_faces[right[crossed]].tolist(),
            )
        )

    def collision_count(self, vertices: np.ndarray) -> int:
        if len(self.pair_i) == 0:
            return 0
        tri_pts = vertices[self.focus_tris]
        mins = tri_pts.min(axis=1)
        maxs = tri_pts.max(axis=1)
        i, j = self.pair_i, self.pair_j
        possible = np.all((mins[i] <= maxs[j]) & (mins[j] <= maxs[i]), axis=1)
        if not np.any(possible):
            return 0
        left, right = i[possible], j[possible]
        ta, tb = tri_pts[left], tri_pts[right]
        crossed = segments_cross_triangles(ta, tb) | segments_cross_triangles(tb, ta)
        return int(np.count_nonzero(crossed))


def build_vertex_adjacency(triangles: np.ndarray, n_verts: int) -> list[set[int]]:
    """从三角面索引构建 1 环顶点邻接表。"""
    adj: list[set[int]] = [set() for _ in range(n_verts)]
    for a, b, c in triangles.tolist():
        adj[a].add(b)
        adj[a].add(c)
        adj[b].add(a)
        adj[b].add(c)
        adj[c].add(a)
        adj[c].add(b)
    return adj


def expand_vertex_rings(
    triangles: np.ndarray,
    n_verts: int,
    seed_vertices: Iterable[int],
    rings: int = 1,
) -> np.ndarray:
    """从种子顶点出发执行 N 环拓扑 BFS 邻域扩展。"""
    visited = {int(v) for v in seed_vertices if 0 <= int(v) < n_verts}
    if not visited or rings <= 0:
        return np.asarray(sorted(visited), dtype=np.int32)

    adj = build_vertex_adjacency(triangles, n_verts)
    frontier = set(visited)
    for _ in range(int(rings)):
        next_frontier: set[int] = set()
        for u in frontier:
            for nb in adj[u]:
                if nb not in visited:
                    visited.add(nb)
                    next_frontier.add(nb)
        frontier = next_frontier
        if not frontier:
            break
    return np.asarray(sorted(visited), dtype=np.int32)


def build_editable_region(
    triangles: np.ndarray,
    n_verts: int,
    seed_vertices: Iterable[int],
    expand_rings: int = 1,
    focus_extra_rings: int = 2,
    locked_mask: np.ndarray | None = None,
    extra_editable: Iterable[int] | None = None,
    patch_restrict: Iterable[int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """生成可编辑区顶点与关注区面片，严格排除锁定顶点组并支持补丁范围约束。"""
    region_verts = expand_vertex_rings(triangles, n_verts, seed_vertices, rings=expand_rings)
    if extra_editable is not None:
        extra_arr = np.asarray([int(v) for v in extra_editable if 0 <= int(v) < n_verts], dtype=np.int32)
        if len(extra_arr):
            region_verts = np.union1d(region_verts, extra_arr)

    if patch_restrict is not None:
        patch_arr = np.asarray(list(patch_restrict), dtype=np.int32)
        region_verts = np.intersect1d(region_verts, patch_arr)

    if locked_mask is not None:
        unlocked = ~np.asarray(locked_mask, dtype=bool)
        region_verts = region_verts[unlocked[region_verts]]

    focus_verts = expand_vertex_rings(
        triangles,
        n_verts,
        np.union1d(region_verts, np.asarray(list(seed_vertices), dtype=np.int32)),
        rings=max(1, int(focus_extra_rings)),
    )
    focus_mask = np.zeros(n_verts, dtype=bool)
    focus_mask[focus_verts] = True
    focus_faces = np.flatnonzero(focus_mask[triangles].any(axis=1)).astype(np.int32)
    return region_verts.astype(np.int32), focus_faces


def split_seed_clusters(
    triangles: np.ndarray,
    n_verts: int,
    seed_vertices: Iterable[int],
    bridge_rings: int = 2,
) -> list[np.ndarray]:
    """将碰撞种子按拓扑网格孤岛拆分为独立的连通簇，避免分离衣物或饰品混入当前皮肤关节。"""
    seeds = sorted({int(v) for v in seed_vertices if 0 <= int(v) < n_verts})
    if not seeds:
        return []
    adj = build_vertex_adjacency(triangles, n_verts)
    seed_set = set(seeds)
    visited_seeds: set[int] = set()
    clusters: list[np.ndarray] = []

    for start in seeds:
        if start in visited_seeds:
            continue
        cluster_seeds: set[int] = {start}
        visited_seeds.add(start)
        queue = [start]
        while queue:
            cur = queue.pop()
            # 沿网格边最多向外走 bridge_rings 环，聚合同一局部曲面上的种子点
            local_vis = {cur}
            frontier = {cur}
            for _ in range(max(1, int(bridge_rings))):
                nxt: set[int] = set()
                for u in frontier:
                    for nb in adj[u]:
                        if nb not in local_vis:
                            local_vis.add(nb)
                            nxt.add(nb)
                            if nb in seed_set and nb not in visited_seeds:
                                visited_seeds.add(nb)
                                cluster_seeds.add(nb)
                                queue.append(nb)
                frontier = nxt
                if not frontier:
                    break
        clusters.append(np.asarray(sorted(cluster_seeds), dtype=np.int32))

    clusters.sort(key=lambda arr: (-len(arr), int(arr[0])))
    return clusters


@dataclass
class PoseDiagnosis:
    pose_index: int
    label: str
    frame: int | None
    collision_pairs: list[tuple[int, int]]
    collision_faces: list[int]
    seed_vertices: list[int]

    @property
    def collision_count(self) -> int:
        return len(self.collision_pairs)


@dataclass
class DiagnosisReport:
    per_pose: list[PoseDiagnosis]
    bad_pose_indices: list[int]
    all_collision_faces: np.ndarray
    all_seed_vertices: np.ndarray
    total_collisions: int
    rest_ignore_pairs: set[tuple[int, int]]
    seed_clusters: list[np.ndarray]


def diagnose_snapshot_poses(
    snapshot: RigAssetSnapshot,
    focus_faces: Sequence[int] | None = None,
    rest_coincident_eps: float = 1e-5,
    prefer_bvh: bool = True,
    ignore_rest_intersections: bool = True,
    require_motion_eps: float = 1e-6,
) -> DiagnosisReport:
    """扫描快照中全部采样姿态的姿态新增非邻接自交。

    自动剔除静止姿态下本来就存在的历史穿模（如发片或分层饰品重叠）与完全静止未移动的面片对。
    """
    rest_ignore: set[tuple[int, int]] | None = None
    if ignore_rest_intersections:
        rest_ignore = set(
            detect_self_intersections(
                snapshot.rest_verts,
                snapshot.triangles,
                snapshot.rest_verts,
                focus_faces=focus_faces,
                rest_coincident_eps=rest_coincident_eps,
                prefer_bvh=prefer_bvh,
            )
        )

    per_pose: list[PoseDiagnosis] = []
    bad_poses: list[int] = []
    all_faces: set[int] = set()
    all_seeds: set[int] = set()
    total_collisions = 0

    for p_idx in range(snapshot.pose_channels.shape[0]):
        deformed = full_lbs_skin(
            snapshot.rest_verts,
            snapshot.weights,
            snapshot.pose_channels[p_idx],
            preserve_volume=snapshot.preserve_volume,
        )
        pairs = detect_self_intersections(
            deformed,
            snapshot.triangles,
            snapshot.rest_verts,
            focus_faces=focus_faces,
            rest_coincident_eps=rest_coincident_eps,
            prefer_bvh=prefer_bvh,
            ignore_pairs=rest_ignore,
            require_motion_eps=require_motion_eps,
        )
        faces_set: set[int] = set()
        seeds_set: set[int] = set()
        for f1, f2 in pairs:
            faces_set.add(f1)
            faces_set.add(f2)
            for v in snapshot.triangles[f1].tolist():
                seeds_set.add(int(v))
            for v in snapshot.triangles[f2].tolist():
                seeds_set.add(int(v))

        if pairs:
            bad_poses.append(p_idx)
            total_collisions += len(pairs)
            all_faces.update(faces_set)
            all_seeds.update(seeds_set)

        per_pose.append(
            PoseDiagnosis(
                pose_index=p_idx,
                label=snapshot.pose_labels[p_idx],
                frame=snapshot.pose_frames[p_idx],
                collision_pairs=pairs,
                collision_faces=sorted(faces_set),
                seed_vertices=sorted(seeds_set),
            )
        )

    all_seeds_arr = np.asarray(sorted(all_seeds), dtype=np.int32)
    clusters = split_seed_clusters(snapshot.triangles, len(snapshot.rest_verts), all_seeds_arr)
    return DiagnosisReport(
        per_pose=per_pose,
        bad_pose_indices=bad_poses,
        all_collision_faces=np.asarray(sorted(all_faces), dtype=np.int32),
        all_seed_vertices=all_seeds_arr,
        total_collisions=total_collisions,
        rest_ignore_pairs=rest_ignore or set(),
        seed_clusters=clusters,
    )
