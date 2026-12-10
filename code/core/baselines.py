"""
Classical Graph & Greedy Baselines (100% pure Python):
- Handwritten Union-Find + Kruskal MST Backbone (Lec.8 Greedy)
- Demand-Driven Greedy Line Growth
"""
from typing import Dict, List, Set, Tuple

from core.city_model import City
from core.evaluator import MetroLine, MetroNetwork


class UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1
        return True


def _longest_path_in_subgraph(
    adj: Dict[int, List[int]], active_edges: Set[Tuple[int, int]], start_nodes: Set[int]
) -> List[int]:
    """Double-BFS tree diameter on remaining MST edges to extract a clean long metro line."""
    if not active_edges:
        return []

    def bfs_farthest(src: int) -> Tuple[int, Dict[int, int]]:
        q = [src]
        parent = {src: -1}
        head = 0
        far = src
        while head < len(q):
            u = q[head]
            head += 1
            far = u
            for v in adj[u]:
                ek = (u, v) if u < v else (v, u)
                if ek in active_edges and v not in parent:
                    parent[v] = u
                    q.append(v)
        return far, parent

    # Pick largest connected component among remaining edges
    visited: Set[int] = set()
    best_path: List[int] = []
    for node in start_nodes:
        if node in visited:
            continue
        a, _ = bfs_farthest(node)
        b, parent = bfs_farthest(a)
        # Mark component visited
        cur = b
        path: List[int] = []
        while cur != -1:
            path.append(cur)
            cur = parent[cur]
        for x in parent:
            visited.add(x)
        if len(path) > len(best_path):
            best_path = path
    return best_path


def build_mst_baseline(city: City, num_lines: int = 4) -> MetroNetwork:
    """
    Lec.8 Kruskal MST Backbone:
    Constructs minimum-build-cost spanning tree, then decomposes it into K lines
    by iteratively extracting the tree diameter (longest remaining path).
    The retained lines form a low-cost, loop-free subset of the spanning tree.
    The line count can leave some stations outside the service network.
    """
    n = city.n
    edges: List[Tuple[float, int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            edges.append((city.build_cost[i][j], i, j))
    edges.sort(key=lambda e: e[0])

    uf = UnionFind(n)
    adj: Dict[int, List[int]] = {i: [] for i in range(n)}
    active_edges: Set[Tuple[int, int]] = set()
    for _, u, v in edges:
        if uf.union(u, v):
            adj[u].append(v)
            adj[v].append(u)
            active_edges.add((u, v) if u < v else (v, u))

    lines: List[MetroLine] = []
    for lid in range(num_lines):
        if not active_edges:
            break
        active_nodes: Set[int] = set()
        for u, v in active_edges:
            active_nodes.add(u)
            active_nodes.add(v)
        path = _longest_path_in_subgraph(adj, active_edges, active_nodes)
        if len(path) < 2:
            break
        # Extend endpoints by 1 hop into already-covered tree if possible so lines share a transfer hub
        if lid > 0:
            for end_idx in (0, -1):
                end_node = path[end_idx]
                for nb in adj[end_node]:
                    if nb not in path:
                        if end_idx == 0:
                            path.insert(0, nb)
                        else:
                            path.append(nb)
                        break
        lines.append(MetroLine(lid, path, is_loop=False))
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            ek = (u, v) if u < v else (v, u)
            active_edges.discard(ek)

    return MetroNetwork(lines)


def build_greedy_demand_baseline(city: City, num_lines: int = 4) -> MetroNetwork:
    """
    Demand-Driven Greedy Line Growth:
    Seeds K lines from top-demand hubs and greedily appends the highest
    (demand / cost) unvisited neighbor until budget or max stations is reached.
    """
    n = city.n
    # Total activity per station
    activity = [
        sum(city.od[i][j] + city.od[j][i] for j in range(n)) for i in range(n)
    ]
    ranked = sorted(range(n), key=lambda i: activity[i], reverse=True)

    # Pick well-separated seed hubs
    seeds: List[int] = []
    for s in ranked:
        if all(city.dist[s][prev] > 18.0 for prev in seeds):
            seeds.append(s)
        if len(seeds) == num_lines:
            break

    lines: List[MetroLine] = [MetroLine(i, [seeds[i]], False) for i in range(len(seeds))]
    used_budget = 0.0
    tunnels = 0
    built: Set[Tuple[int, int]] = set()
    covered: Set[int] = set(seeds)

    # Round-robin greedy extension
    for _ in range(n * 2):
        progressed = False
        for ln in lines:
            if len(ln.stations) >= 10:
                continue
            best_gain = -1.0
            best_choice = None
            for end_side in (0, 1):  # 0 = prepend, 1 = append
                cur = ln.stations[0] if end_side == 0 else ln.stations[-1]
                for cand in range(n):
                    if cand in ln.stations:
                        continue
                    ek = (cur, cand) if cur < cand else (cand, cur)
                    c_cost = city.build_cost[cur][cand] * (0.65 if ek in built else 1.0)
                    new_t = 1 if (ek not in built and city.crosses_river[cur][cand]) else 0
                    if used_budget + c_cost > city.budget_max or tunnels + new_t > city.max_tunnels:
                        continue
                    # Avoid sharp backtrack
                    if len(ln.stations) >= 2:
                        prev = ln.stations[1] if end_side == 0 else ln.stations[-2]
                        if city.angle_degrees(prev, cur, cand) < 65.0:
                            continue
                    # Score: OD flow to existing stations on this line + uncovered bonus
                    od_gain = sum(city.od[cand][s] + city.od[s][cand] for s in ln.stations)
                    if cand not in covered:
                        od_gain *= 1.6
                    gain = od_gain / max(c_cost, 1.0)
                    if gain > best_gain:
                        best_gain = gain
                        best_choice = (end_side, cand, ek, c_cost, new_t)
            if best_choice is not None:
                end_side, cand, ek, c_cost, new_t = best_choice
                if end_side == 0:
                    ln.stations.insert(0, cand)
                else:
                    ln.stations.append(cand)
                used_budget += c_cost
                tunnels += new_t
                built.add(ek)
                covered.add(cand)
                progressed = True
        if not progressed:
            break

    return MetroNetwork(lines)
