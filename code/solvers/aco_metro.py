"""
Congestion-Aware Ant Colony Optimization (ACO) for Mini Metro Growth (Lec.13).
100% Pure Python, zero external algorithm libraries.
Inspired by Physarum / Tokyo Metro bio-network self-organization:
  - Pheromone matrix tau[u][v] reinforces edges used by low-objective metro networks.
  - Heuristic visibility eta[u][v] = (OD_demand^0.65) / (build_cost^1.25).
  - Innovation (Congestion Anti-Feedback): tracks exceeding capacity on the best network
    receive extra pheromone evaporation, driving subsequent ants to open parallel corridors!
"""
import math
import random
from typing import List, Set, Tuple

from core.city_model import City
from core.evaluator import EvalResult, MetroEvaluator, MetroLine, MetroNetwork


def _straighten_line_2opt(city: City, st: List[int]) -> None:
    m = len(st)
    if m < 4:
        return
    for i in range(m - 2):
        for j in range(i + 2, m):
            u, v = st[i], st[i + 1]
            a = st[j]
            b = st[j + 1] if j + 1 < m else -1
            old_c = city.build_cost[u][v] + (city.build_cost[a][b] if b != -1 else 0.0)
            new_c = city.build_cost[u][a] + (city.build_cost[v][b] if b != -1 else 0.0)
            if new_c + 1e-6 < old_c:
                st[i + 1 : j + 1] = reversed(st[i + 1 : j + 1])


def run_aco_metro(
    city: City,
    evaluator: MetroEvaluator,
    num_lines: int = 4,
    num_ants: int = 16,
    iterations: int = 45,
    alpha: float = 1.0,
    beta: float = 2.2,
    rho: float = 0.22,
    seed: int = 42,
    congestion_feedback: bool = True,
) -> Tuple[MetroNetwork, EvalResult, List[Tuple[int, float, float]]]:
    """
    Bio-inspired ACO Metro Growth Engine.
    Returns (best_net, best_eval, history=[(iter, best_obj, avg_commute), ...]).
    """
    rng = random.Random(seed)
    n = city.n
    if not 1 <= num_lines <= n or num_ants < 1 or iterations < 1:
        raise ValueError("ACO requires one seed station per line, at least one ant and one round")

    # Precompute station activity & heuristic visibility matrix eta[u][v]
    activity = [sum(city.od[i][j] + city.od[j][i] for j in range(n)) for i in range(n)]
    top_hubs = sorted(range(n), key=lambda i: activity[i], reverse=True)

    tau = [[1.0] * n for _ in range(n)]
    eta = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                dem = city.od[i][j] + city.od[j][i] + 5.0
                c = max(city.build_cost[i][j], 2.0)
                eta[i][j] = (dem ** 0.60) / (c ** 1.35)

    best_net: MetroNetwork = MetroNetwork([])
    best_ev: EvalResult = None  # type: ignore
    history: List[Tuple[int, float, float]] = []

    def construct_ant_network() -> MetroNetwork:
        # Pick K diverse high-demand starting stations
        seeds: List[int] = []
        pool = list(top_hubs[: min(n, max(num_lines * 3, 10))])
        rng.shuffle(pool)
        for s in pool:
            if all(city.dist[s][prev] > 14.0 for prev in seeds):
                seeds.append(s)
            if len(seeds) == num_lines:
                break
        while len(seeds) < num_lines:
            c = rng.randrange(n)
            if c not in seeds:
                seeds.append(c)

        lines = [MetroLine(i, [seeds[i]], False) for i in range(num_lines)]
        used_budget = 0.0
        tunnels = 0
        built: Set[Tuple[int, int]] = set()
        covered: Set[int] = set(seeds)

        # Round-robin probabilistic ant walk
        max_len = min(11, max(5, n // num_lines + 4))
        for _ in range(max_len * 2):
            moved = False
            for ln in lines:
                if len(ln.stations) >= max_len:
                    continue
                end_side = 1 if rng.random() < 0.6 else 0
                cur = ln.stations[-1] if end_side == 1 else ln.stations[0]
                prev = ln.stations[-2] if (end_side == 1 and len(ln.stations) >= 2) else (
                    ln.stations[1] if (end_side == 0 and len(ln.stations) >= 2) else -1
                )

                cands: List[Tuple[int, float, Tuple[int, int], float, int]] = []
                total_w = 0.0
                for nxt in range(n):
                    if nxt in ln.stations:
                        continue
                    ek = (cur, nxt) if cur < nxt else (nxt, cur)
                    inc_c = city.build_cost[cur][nxt] * (0.65 if ek in built else 1.0)
                    inc_t = 1 if (ek not in built and city.crosses_river[cur][nxt]) else 0
                    if used_budget + inc_c > city.budget_max or tunnels + inc_t > city.max_tunnels:
                        continue
                    if prev != -1 and city.angle_degrees(prev, cur, nxt) < 55.0:
                        continue
                    # Uncovered bonus encourages full city coverage
                    cov_bonus = 2.4 if nxt not in covered else 1.0
                    w = (tau[cur][nxt] ** alpha) * (eta[cur][nxt] ** beta) * cov_bonus
                    if w > 0.0:
                        cands.append((nxt, w, ek, inc_c, inc_t))
                        total_w += w

                if not cands:
                    continue
                # Roulette wheel selection
                r = rng.random() * total_w
                acc = 0.0
                chosen = cands[-1]
                for item in cands:
                    acc += item[1]
                    if acc >= r:
                        chosen = item
                        break
                nxt, _, ek, inc_c, inc_t = chosen
                if end_side == 1:
                    ln.stations.append(nxt)
                else:
                    ln.stations.insert(0, nxt)
                used_budget += inc_c
                tunnels += inc_t
                built.add(ek)
                covered.add(nxt)
                moved = True
            if not moved:
                break

        # 2-opt may replace shared or river-crossing edges. Check the new network.
        net = MetroNetwork(lines)
        for ln in lines:
            previous = list(ln.stations)
            _straighten_line_2opt(city, ln.stations)
            if ln.stations != previous and not evaluator.within_limits(*evaluator.construction(net)):
                ln.stations = previous

        for ln in lines:
            if len(ln.stations) >= 5 and city.dist[ln.stations[-1]][ln.stations[0]] < 38.0:
                ln.is_loop = True
                if not evaluator.within_limits(*evaluator.construction(net)) or rng.random() >= 0.35:
                    ln.is_loop = False

        return net

    for it in range(1, iterations + 1):
        iter_solutions: List[Tuple[MetroNetwork, EvalResult]] = []
        for _ in range(num_ants):
            ant_net = construct_ant_network()
            ant_ev = evaluator.evaluate(ant_net)
            iter_solutions.append((ant_net, ant_ev))
            if best_ev is None or ant_ev.objective < best_ev.objective:
                best_net, best_ev = ant_net.copy(), ant_ev

        # Global pheromone evaporation
        keep = 1.0 - rho
        for i in range(n):
            row = tau[i]
            for j in range(n):
                row[j] = max(0.08, row[j] * keep)

        # Deposit pheromones from top-3 iteration ants + global elitist ant
        iter_solutions.sort(key=lambda x: x[1].objective)
        depositors = iter_solutions[:3] + [(best_net, best_ev)]
        for rank_idx, (s_net, s_ev) in enumerate(depositors):
            weight = 2.0 if rank_idx == len(depositors) - 1 else (1.0 / (rank_idx + 1))
            delta = weight * (35.0 / max(s_ev.objective, 1.0))
            for u, v in s_net.edge_set():
                tau[u][v] = min(12.0, tau[u][v] + delta)
                tau[v][u] = tau[u][v]

        # Congestion Anti-Feedback Damping: discourage overloaded tracks so ants carve relief routes!
        if congestion_feedback:
            for (u, v), fl in best_ev.edge_flows.items():
                if fl > evaluator.edge_capacity * 1.05:
                    tau[u][v] = max(0.08, tau[u][v] * 0.78)
                    tau[v][u] = tau[u][v]

        history.append((it, best_ev.objective, best_ev.avg_commute_min))

    return best_net, best_ev, history
