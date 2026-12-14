"""
Branch and bound for up to a fixed number of simple open metro lines.
Enumeration can be complete for very small instances, or restricted to nearby stations.
"""
from dataclasses import dataclass
import time
from typing import List, Set, Tuple

from core.city_model import City
from core.evaluator import EvalResult, MetroEvaluator, MetroLine, MetroNetwork


@dataclass
class BnBResult:
    best_net: MetroNetwork
    best_eval: EvalResult
    nodes_explored: int
    nodes_pruned: int
    timed_out: bool
    runtime_sec: float


def solve_branch_and_bound(
    city: City,
    evaluator: MetroEvaluator,
    init_net: MetroNetwork,
    max_lines: int = 2,
    time_limit_sec: float = 3.0,
    complete: bool = False,
) -> BnBResult:
    """
    With complete=True the domain contains at most max_lines open lines without
    repeated stations. Budget and tunnel limits apply. A time limit may stop either mode.
    """
    t0 = time.perf_counter()
    n = city.n
    best_net = MetroNetwork([])
    best_ev = evaluator.evaluate(best_net)
    if max_lines < 0:
        raise ValueError("max_lines must be nonnegative")
    if max_lines == 0 or n < 2:
        return BnBResult(best_net, best_ev, 0, 0, False, time.perf_counter() - t0)
    line_ids = {line.line_id for line in init_net.lines}
    if len(line_ids) == len(init_net.lines) <= max_lines and all(
        not line.is_loop and 2 <= len(line.stations) <= n
        and len(set(line.stations)) == len(line.stations)
        and all(0 <= station < n for station in line.stations)
        for line in init_net.lines
    ):
        initial = evaluator.evaluate(init_net)
        if initial.objective < best_ev.objective and evaluator.within_limits(initial.total_cost, initial.num_tunnels):
            best_net, best_ev = init_net.copy(), initial
    best_obj = best_ev.objective

    # Precompute ideal lower bound for each station if served vs unserved
    inv_speed = 1.0 / evaluator.metro_speed
    min_trip = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                min_trip[i][j] = min(
                    city.dist[i][j] * inv_speed + evaluator.dwell_time,
                    evaluator.fallback_time[i][j],
                )

    # Order candidate stations by descending total OD demand for faster pruning
    demand_rank = sorted(
        range(n),
        key=lambda i: sum(city.od[i][j] + city.od[j][i] for j in range(n)),
        reverse=True,
    )

    # Precompute minimum possible remaining cost to connect an uncovered station
    min_inc_cost = [
        min(city.build_cost[i][j] for j in range(n) if j != i) for i in range(n)
    ]

    nodes_explored = 0
    nodes_pruned = 0
    timed_out = False

    def optimistic_lower_bound(covered: Set[int], cur_cost: float) -> float:
        """
        Admissible lower bound:
        Any station that CANNOT be reached within remaining budget MUST pay fallback car time!
        """
        rem_budget = city.budget_max + 1e-8 - cur_cost
        unreachable = {
            s for s in range(n) if (s not in covered and min_inc_cost[s] > rem_budget)
        }
        wt = 0.0
        od = city.od
        fb = evaluator.fallback_time
        for i in range(n):
            if i in unreachable:
                for j in range(n):
                    if i != j:
                        wt += od[i][j] * fb[i][j]
            else:
                for j in range(n):
                    if i != j:
                        if j in unreachable:
                            wt += od[i][j] * fb[i][j]
                        else:
                            wt += od[i][j] * min_trip[i][j]
        return wt / city.total_demand

    def dfs(
        lines: List[List[int]],
        cur_line_idx: int,
        built_edges: Set[Tuple[int, int]],
        cur_cost: float,
        cur_tunnels: int,
    ) -> None:
        nonlocal best_net, best_ev, best_obj, nodes_explored, nodes_pruned, timed_out
        if timed_out:
            return
        if (time.perf_counter() - t0) > time_limit_sec:
            timed_out = True
            return

        nodes_explored += 1
        covered = {s for ln in lines for s in ln}

        # Pruning 1: Budget / Tunnel hard bound
        if not evaluator.within_limits(cur_cost, cur_tunnels):
            nodes_pruned += 1
            return

        # Pruning 2: Admissible Lower Bound check
        lb = optimistic_lower_bound(covered, cur_cost)
        if lb >= best_obj:
            nodes_pruned += 1
            return

        # Evaluate current partial network if all active lines have >= 2 stations
        valid_lines = [MetroLine(i, list(ln), False) for i, ln in enumerate(lines) if len(ln) >= 2]
        if valid_lines:
            cand_net = MetroNetwork(valid_lines)
            cand_ev = evaluator.evaluate(cand_net)
            if cand_ev.objective < best_obj:
                best_obj = cand_ev.objective
                best_net = cand_net
                best_ev = cand_ev

        cur_ln = lines[cur_line_idx]

        # Branch A: Extend current line with a nearby unvisited station
        if len(cur_ln) < (n if complete else min(n, 6)):
            last = cur_ln[-1] if cur_ln else -1
            candidates = demand_rank if last == -1 else sorted(
                [s for s in range(n) if s not in cur_ln],
                key=lambda s: city.build_cost[last][s],
            )
            # Candidate caps in the restricted mode are a search heuristic.
            if not complete and cur_line_idx == 0 and last == -1:
                candidates = candidates[:3]
            elif not complete and last != -1:
                candidates = candidates[:4]

            for nxt in candidates:
                if last == -1:
                    cur_ln.append(nxt)
                    dfs(lines, cur_line_idx, built_edges, cur_cost, cur_tunnels)
                    cur_ln.pop()
                else:
                    if not complete and len(cur_ln) >= 2 and city.angle_degrees(cur_ln[-2], last, nxt) < 50.0:
                        nodes_pruned += 1
                        continue
                    ek = (last, nxt) if last < nxt else (nxt, last)
                    is_new = ek not in built_edges
                    inc_c = city.build_cost[last][nxt] * (1.0 if is_new else 0.65)
                    inc_t = 1 if (is_new and city.crosses_river[last][nxt]) else 0
                    if not evaluator.within_limits(cur_cost + inc_c, cur_tunnels + inc_t):
                        nodes_pruned += 1
                        continue
                    cur_ln.append(nxt)
                    if is_new:
                        built_edges.add(ek)
                    dfs(lines, cur_line_idx, built_edges, cur_cost + inc_c, cur_tunnels + inc_t)
                    if is_new:
                        built_edges.remove(ek)
                    cur_ln.pop()

        # Branch B: Start next metro line (if current line has >= 2 stations)
        if cur_line_idx + 1 < max_lines and len(cur_ln) >= 2:
            dfs(lines, cur_line_idx + 1, built_edges, cur_cost, cur_tunnels)

    init_lines: List[List[int]] = [[] for _ in range(max_lines)]
    dfs(init_lines, 0, set(), 0.0, 0)

    return BnBResult(
        best_net=best_net,
        best_eval=best_ev,
        nodes_explored=nodes_explored,
        nodes_pruned=nodes_pruned,
        timed_out=timed_out,
        runtime_sec=time.perf_counter() - t0,
    )
