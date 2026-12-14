"""
Pure-Python Metro Network Evaluator:
- Handwritten Binary Min-Heap (Lec.5 Transform-and-Conquer, ZERO heapq!)
- Expanded Transfer Graph: nodes = (station_id, line_id)
- Sparse All-Pairs Dijkstra (Lec.8 Greedy) vs Floyd-Warshall (Lec.7 DP)
- Shortest-path flow assignment, congestion penalties and hub failure resilience
"""
from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Set, Tuple

from core.city_model import City


class MinHeap:
    """Handwritten binary min-heap storing (priority, value) pairs."""

    __slots__ = ("_data",)

    def __init__(self) -> None:
        self._data: List[Tuple[float, int]] = []

    def __len__(self) -> int:
        return len(self._data)

    def push(self, prio: float, val: int) -> None:
        data = self._data
        data.append((prio, val))
        i = len(data) - 1
        while i > 0:
            parent = (i - 1) >> 1
            if data[i][0] < data[parent][0]:
                data[i], data[parent] = data[parent], data[i]
                i = parent
            else:
                break

    def pop(self) -> Tuple[float, int]:
        data = self._data
        top = data[0]
        last = data.pop()
        n = len(data)
        if n > 0:
            data[0] = last
            i = 0
            while True:
                left = (i << 1) + 1
                right = left + 1
                smallest = i
                if left < n and data[left][0] < data[smallest][0]:
                    smallest = left
                if right < n and data[right][0] < data[smallest][0]:
                    smallest = right
                if smallest != i:
                    data[i], data[smallest] = data[smallest], data[i]
                    i = smallest
                else:
                    break
        return top


LINE_COLORS = [
    ("#E63946", "Red Line 1"),     # Red
    ("#1D70B8", "Blue Line 2"),    # Blue
    ("#2A9D8F", "Green Line 3"),   # Teal/Green
    ("#F4A261", "Amber Line 4"),   # Amber/Orange
    ("#7B2CBF", "Purple Line 5"),  # Purple
]


@dataclass
class MetroLine:
    line_id: int
    stations: List[int]  # ordered station ids (no duplicates)
    is_loop: bool = False

    def edges(self) -> List[Tuple[int, int]]:
        n = len(self.stations)
        if n < 2:
            return []
        res = [(self.stations[i], self.stations[i + 1]) for i in range(n - 1)]
        if self.is_loop and n >= 3:
            res.append((self.stations[-1], self.stations[0]))
        return res

    def copy(self) -> "MetroLine":
        return MetroLine(self.line_id, list(self.stations), self.is_loop)


@dataclass
class MetroNetwork:
    lines: List[MetroLine]

    def copy(self) -> "MetroNetwork":
        return MetroNetwork([ln.copy() for ln in self.lines])

    def edge_set(self) -> Set[Tuple[int, int]]:
        es: Set[Tuple[int, int]] = set()
        for ln in self.lines:
            for u, v in ln.edges():
                es.add((u, v) if u < v else (v, u))
        return es


@dataclass
class EvalResult:
    objective: float
    avg_commute_min: float
    served_ratio: float
    total_cost: float
    num_tunnels: int
    max_edge_load: float
    overloaded_hubs: int
    congestion_penalty: float
    sharp_angle_penalty: float
    budget_penalty: float
    resilience_degradation: float
    edge_flows: Dict[Tuple[int, int], float]
    station_transfers: Dict[int, float]
    station_lines: Dict[int, List[int]]


class MetroEvaluator:
    """
    Evaluates a MetroNetwork using an Expanded Transfer Graph:
    - Default speed: 2.6 map-units/min, with 0.6 min dwell per track segment
    - Station entry and exit: 2.25 min each, with another 4.5 min per line change
    - Road fallback: 0.60 map-units/min plus 15 min
    """

    def __init__(
        self,
        city: City,
        metro_speed: float = 2.6,
        dwell_time: float = 0.6,
        transfer_penalty: float = 4.5,
        edge_capacity: float = 1600.0,
        hub_capacity: float = 1350.0,
    ):
        self.city = city
        self.metro_speed = metro_speed
        self.dwell_time = dwell_time
        self.transfer_penalty = transfer_penalty
        self.edge_capacity = edge_capacity
        self.hub_capacity = hub_capacity

        # Precompute car/bus fallback travel time for unserved OD pairs
        self.fallback_time: List[List[float]] = [[0.0] * city.n for _ in range(city.n)]
        for i in range(city.n):
            for j in range(city.n):
                if i != j:
                    self.fallback_time[i][j] = city.dist[i][j] / 0.60 + 15.0

    def _build_expanded_graph(
        self, net: MetroNetwork, banned_station: int = -1
    ) -> Tuple[List[List[Tuple[int, float, int, int]]], Dict[int, List[int]], int]:
        """
        Node indexing:
        - 0 .. N-1: physical station "super-nodes" (board/alight)
        - N .. M-1: (station, line) state nodes
        Edge tuple: (neighbor_node, weight_min, phys_u, phys_v)
          phys_u >= 0 indicates a physical track edge; phys_u == -1 indicates boarding/transfer
        """
        n = self.city.n
        station_lines: Dict[int, List[int]] = {i: [] for i in range(n)}
        state_id: Dict[Tuple[int, int], int] = {}
        next_id = n

        for ln in net.lines:
            if len(ln.stations) < 2:
                continue
            for s in ln.stations:
                if s == banned_station:
                    continue
                if ln.line_id not in station_lines[s]:
                    station_lines[s].append(ln.line_id)
                if (s, ln.line_id) not in state_id:
                    state_id[(s, ln.line_id)] = next_id
                    next_id += 1

        adj: List[List[Tuple[int, float, int, int]]] = [[] for _ in range(next_id)]

        # Boarding / alighting edges between super-node s and (s, line)
        # Entry and exit each cost half the transfer penalty.
        # Changing lines via the station hall costs the full penalty.
        half_t = self.transfer_penalty * 0.5
        for (s, lid), nid in state_id.items():
            adj[s].append((nid, half_t, -1, s))
            adj[nid].append((s, half_t, -1, s))

        # Track edges along each line
        dist_mat = self.city.dist
        inv_speed = 1.0 / self.metro_speed
        dwell = self.dwell_time
        for ln in net.lines:
            lid = ln.line_id
            for u, v in ln.edges():
                if u == banned_station or v == banned_station:
                    continue
                nu = state_id[(u, lid)]
                nv = state_id[(v, lid)]
                w = dist_mat[u][v] * inv_speed + dwell
                adj[nu].append((nv, w, u, v))
                adj[nv].append((nu, w, v, u))

        return adj, station_lines, next_id

    def _dijkstra_from_source(
        self, src: int, adj: List[List[Tuple[int, float, int, int]]], num_nodes: int
    ) -> Tuple[List[float], List[int], List[Tuple[int, int]]]:
        inf = 1e18
        dist = [inf] * num_nodes
        parent = [-1] * num_nodes
        parent_edge = [(-1, -1)] * num_nodes
        dist[src] = 0.0
        heap = MinHeap()
        heap.push(0.0, src)

        while len(heap) > 0:
            d, u = heap.pop()
            if d > dist[u]:
                continue
            for v, w, pu, pv in adj[u]:
                nd = d + w
                if nd < dist[v]:
                    dist[v] = nd
                    parent[v] = u
                    parent_edge[v] = (pu, pv)
                    heap.push(nd, v)
        return dist, parent, parent_edge

    def sparse_dijkstra_all_pairs(self, net: MetroNetwork) -> List[List[float]]:
        """Pure all-pairs shortest paths via N runs of Handwritten-Heap Dijkstra O(N * E log V)."""
        adj, station_lines, num_nodes = self._build_expanded_graph(net)
        n = self.city.n
        inf = 1e18
        res: List[List[float]] = []
        for s in range(n):
            if not station_lines[s]:
                row = [inf] * n
                row[s] = 0.0
                res.append(row)
            else:
                d, _, _ = self._dijkstra_from_source(s, adj, num_nodes)
                res.append(d[:n])
        return res

    def floyd_all_pairs(self, net: MetroNetwork) -> List[List[float]]:
        """Handwritten Floyd-Warshall (Lec.7 DP) for direct complexity benchmark vs Sparse Dijkstra."""
        adj, _, num_nodes = self._build_expanded_graph(net)
        inf = 1e18
        D = [[inf] * num_nodes for _ in range(num_nodes)]
        for u in range(num_nodes):
            D[u][u] = 0.0
            for v, w, _, _ in adj[u]:
                if w < D[u][v]:
                    D[u][v] = w
        for k in range(num_nodes):
            Dk = D[k]
            for i in range(num_nodes):
                Dik = D[i][k]
                if Dik >= inf:
                    continue
                Di = D[i]
                for j in range(num_nodes):
                    cand = Dik + Dk[j]
                    if cand < Di[j]:
                        Di[j] = cand
        n = self.city.n
        return [[D[i][j] for j in range(n)] for i in range(n)]

    def construction(self, net: MetroNetwork) -> Tuple[float, int]:
        """Return cost and count of distinct station pairs whose track crosses the river."""
        total_cost = 0.0
        num_tunnels = 0
        built_edges: Set[Tuple[int, int]] = set()
        for ln in net.lines:
            for u, v in ln.edges():
                e = (u, v) if u < v else (v, u)
                mult = 0.65 if e in built_edges else 1.0
                total_cost += self.city.build_cost[u][v] * mult
                if e not in built_edges:
                    built_edges.add(e)
                    if self.city.crosses_river[u][v]:
                        num_tunnels += 1
        return total_cost, num_tunnels

    def within_limits(self, cost: float, tunnels: int) -> bool:
        return cost <= self.city.budget_max + 1e-8 and tunnels <= self.city.max_tunnels

    def evaluate(
        self, net: MetroNetwork, compute_resilience: bool = False, failure_station: Optional[int] = None
    ) -> EvalResult:
        city = self.city
        n = city.n
        total_cost, num_tunnels = self.construction(net)
        sharp_angle_pen = 0.0
        for ln in net.lines:
            st = ln.stations
            m = len(st)
            if m >= 3:
                for i in range(1, m - 1):
                    ang = city.angle_degrees(st[i - 1], st[i], st[i + 1])
                    if ang < 55.0:
                        sharp_angle_pen += (55.0 - ang) * 0.12
                if ln.is_loop:
                    for a, b, c in ((st[-2], st[-1], st[0]), (st[-1], st[0], st[1])):
                        ang = city.angle_degrees(a, b, c)
                        if ang < 55.0:
                            sharp_angle_pen += (55.0 - ang) * 0.12

        # 2. Expanded transfer graph shortest paths + passenger flow assignment
        adj, station_lines, num_nodes = self._build_expanded_graph(net)
        edge_flows: Dict[Tuple[int, int], float] = {}
        station_transfers: Dict[int, float] = {i: 0.0 for i in range(n)}

        weighted_time = 0.0
        served_demand = 0.0
        od = city.od
        fb = self.fallback_time

        for s in range(n):
            if not station_lines[s]:
                for t in range(n):
                    if s != t:
                        weighted_time += od[s][t] * fb[s][t]
                continue

            dist, parent, parent_edge = self._dijkstra_from_source(s, adj, num_nodes)
            for t in range(n):
                if s == t:
                    continue
                dem = od[s][t]
                if dem <= 0.0:
                    continue
                if dist[t] < fb[s][t]:
                    weighted_time += dem * dist[t]
                    served_demand += dem
                    # Backtrack path to accumulate edge flows & hub transfers
                    cur = t
                    while cur != s and cur != -1:
                        pu, pv = parent_edge[cur]
                        if pu >= 0:
                            ek = (pu, pv) if pu < pv else (pv, pu)
                            edge_flows[ek] = edge_flows.get(ek, 0.0) + dem
                        else:
                            # Passing through super-node in the middle of a trip => transfer!
                            if cur < n and cur != s and cur != t:
                                station_transfers[cur] += dem
                        cur = parent[cur]
                else:
                    weighted_time += dem * fb[s][t]

        avg_commute = weighted_time / city.total_demand
        served_ratio = served_demand / city.total_demand

        # 3. BPR nonlinear congestion penalty on tracks and transfer hubs
        congestion_pen = 0.0
        max_edge_load = 0.0
        for _, fl in edge_flows.items():
            rho = fl / self.edge_capacity
            if rho > max_edge_load:
                max_edge_load = rho
            if rho > 0.85:
                congestion_pen += 1.8 * ((rho - 0.85) ** 2) + 0.15 * (rho ** 4)

        overloaded_hubs = 0
        for _, tfl in station_transfers.items():
            rho_h = tfl / self.hub_capacity
            if rho_h > 1.0:
                overloaded_hubs += 1
                congestion_pen += 2.5 * ((rho_h - 1.0) ** 2)

        # 4. Budget & tunnel violation penalties
        budget_pen = 0.0
        if total_cost > city.budget_max + 1e-8:
            over = total_cost - city.budget_max
            budget_pen += 0.35 * over + 0.008 * (over ** 2)
        if num_tunnels > city.max_tunnels:
            budget_pen += 12.0 * (num_tunnels - city.max_tunnels)

        # 5. Optional resilience check (disable busiest transfer hub)
        resilience_deg = 0.0
        if compute_resilience or failure_station is not None:
            busiest = failure_station
            if busiest is None and any(station_transfers.values()):
                busiest = max(station_transfers, key=station_transfers.get)
            if busiest is not None:
                adj_f, sl_f, nn_f = self._build_expanded_graph(net, banned_station=busiest)
                wt_f = 0.0
                for s in range(n):
                    if s == busiest or not sl_f[s]:
                        for t in range(n):
                            if s != t:
                                wt_f += od[s][t] * fb[s][t]
                        continue
                    d_f, _, _ = self._dijkstra_from_source(s, adj_f, nn_f)
                    for t in range(n):
                        if s != t:
                            wt_f += od[s][t] * min(d_f[t], fb[s][t])
                avg_f = wt_f / city.total_demand
                resilience_deg = (avg_f - avg_commute) / max(avg_commute, 1e-6)

        objective = avg_commute + congestion_pen + sharp_angle_pen + budget_pen
        return EvalResult(
            objective=objective,
            avg_commute_min=avg_commute,
            served_ratio=served_ratio,
            total_cost=total_cost,
            num_tunnels=num_tunnels,
            max_edge_load=max_edge_load,
            overloaded_hubs=overloaded_hubs,
            congestion_penalty=congestion_pen,
            sharp_angle_penalty=sharp_angle_pen,
            budget_penalty=budget_pen,
            resilience_degradation=resilience_deg,
            edge_flows=edge_flows,
            station_transfers=station_transfers,
            station_lines=station_lines,
        )
