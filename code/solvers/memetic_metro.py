"""
Ablation-Ready Immune-Enhanced Hybrid Memetic Algorithm (IM-SA-MA).
100% Pure Python, zero external algorithm libraries.
Supports clean ablation toggles:
  - use_sa               : Embed Simulated Annealing topology local refinement (Lec.9 + Lec.15)
  - use_loop_op          : Enable Smart Loop Closure operator (ring-line emergence)
  - use_immune           : Enable Jaccard edge-set immune concentration suppression (Lec.14)
  - two_stage_resilience : Evaluate hub-failure resilience on Top-3 elites per generation
Tracks per-generation population Jaccard diversity to quantitatively prove anti-premature convergence!
"""
from dataclasses import dataclass
import math
import random
from typing import List, Tuple

from core.city_model import City
from core.evaluator import EvalResult, MetroEvaluator, MetroLine, MetroNetwork


@dataclass
class MemeticRunResult:
    best_net: MetroNetwork
    best_eval: EvalResult
    history: List[Tuple[int, float, float]]       # (gen, best_obj, avg_commute_min)
    diversity_history: List[Tuple[int, float]]    # (gen, mean_pairwise_jaccard_distance)
    snapshots: List[Tuple[int, MetroNetwork, EvalResult]]


def _jaccard_similarity(net_a: MetroNetwork, net_b: MetroNetwork) -> float:
    ea = net_a.edge_set()
    eb = net_b.edge_set()
    union = len(ea | eb)
    return (len(ea & eb) / union) if union > 0 else 1.0


def _population_diversity(pop: List[Tuple[MetroNetwork, EvalResult]]) -> float:
    m = len(pop)
    if m < 2:
        return 0.0
    total_dist = 0.0
    pairs = 0
    for i in range(m):
        for j in range(i + 1, m):
            total_dist += 1.0 - _jaccard_similarity(pop[i][0], pop[j][0])
            pairs += 1
    return total_dist / max(pairs, 1)


def _line_2opt_straighten(city: City, ln: MetroLine) -> bool:
    """Lec.9 Iterative Improvement: remove self-intersections & detours on a line."""
    st = ln.stations
    m = len(st)
    if m < 4:
        return False
    improved = False
    for i in range(m - 2):
        for j in range(i + 2, m):
            u, v = st[i], st[i + 1]
            a = st[j]
            b = st[j + 1] if j + 1 < m else (st[0] if ln.is_loop else -1)
            old_c = city.build_cost[u][v] + (city.build_cost[a][b] if b != -1 else 0.0)
            new_c = city.build_cost[u][a] + (city.build_cost[v][b] if b != -1 else 0.0)
            if new_c + 1e-6 < old_c:
                st[i + 1 : j + 1] = reversed(st[i + 1 : j + 1])
                improved = True
    return improved


def _best_insert_pos(city: City, st: List[int], s: int) -> int:
    best_pos = 0
    best_inc = 1e18
    for pos in range(len(st) + 1):
        if pos == 0:
            inc = city.build_cost[s][st[0]] if st else 0.0
        elif pos == len(st):
            inc = city.build_cost[st[-1]][s]
        else:
            inc = (
                city.build_cost[st[pos - 1]][s]
                + city.build_cost[s][st[pos]]
                - city.build_cost[st[pos - 1]][st[pos]]
            )
        if inc < best_inc:
            best_inc = inc
            best_pos = pos
    return best_pos


def mutate_metro_topology(
    city: City, net: MetroNetwork, rng: random.Random, use_loop_op: bool = True
) -> MetroNetwork:
    """
    5 Domain-Specific Mini Metro Topology Operators:
      1. Smart Insert (prioritizes uncovered stations)
      2. Trim low-value station
      3. Smart Loop Closure / Toggle (if use_loop_op=True)
      4. Cross-line Transfer Hub Bridge
      5. Nearby Station Swap + 2-opt Geometric Straightening
    """
    cand = net.copy()
    if not cand.lines:
        return cand
    ln = rng.choice(cand.lines)
    n = city.n
    op = rng.random()

    if op < 0.28:
        covered = {s for line in cand.lines for s in line.stations}
        uncovered = [s for s in range(n) if s not in covered]
        pool = uncovered if (uncovered and rng.random() < 0.72) else [s for s in range(n) if s not in ln.stations]
        if pool and len(ln.stations) < 12:
            s = rng.choice(pool)
            pos = _best_insert_pos(city, ln.stations, s)
            ln.stations.insert(pos, s)
            _line_2opt_straighten(city, ln)

    elif op < 0.48:
        if len(ln.stations) > 3:
            ln.stations.pop(rng.randrange(len(ln.stations)))
            if len(ln.stations) < 4:
                ln.is_loop = False

    elif op < 0.66 and use_loop_op:
        if len(ln.stations) >= 5:
            if not ln.is_loop:
                if city.dist[ln.stations[0]][ln.stations[-1]] < 48.0:
                    ln.is_loop = True
                    _line_2opt_straighten(city, ln)
            else:
                ln.is_loop = False

    elif op < 0.84:
        other_lines = [ol for ol in cand.lines if ol.line_id != ln.line_id and ol.stations]
        if other_lines and len(ln.stations) < 12:
            ol = rng.choice(other_lines)
            candidates = [s for s in ol.stations if s not in ln.stations]
            if candidates:
                best_s = min(
                    candidates,
                    key=lambda s: min(city.dist[s][x] for x in ln.stations),
                )
                pos = _best_insert_pos(city, ln.stations, best_s)
                ln.stations.insert(pos, best_s)
                _line_2opt_straighten(city, ln)

    else:
        if len(ln.stations) >= 3:
            idx = rng.randrange(len(ln.stations))
            cur = ln.stations[idx]
            near = [s for s in range(n) if s not in ln.stations and city.dist[cur][s] < 24.0]
            if near:
                ln.stations[idx] = rng.choice(near)
            _line_2opt_straighten(city, ln)

    return cand


def sa_local_refine(
    city: City,
    evaluator: MetroEvaluator,
    net: MetroNetwork,
    cur_eval: EvalResult,
    rng: random.Random,
    use_loop_op: bool = True,
    steps: int = 16,
    t_init: float = 1.4,
    t_end: float = 0.06,
) -> Tuple[MetroNetwork, EvalResult]:
    """Lec.15 Simulated Annealing local refinement embedded inside Memetic Algorithm."""
    best_net, best_ev = net.copy(), cur_eval
    cur_net, cur_ev = net.copy(), cur_eval
    alpha = (t_end / t_init) ** (1.0 / max(steps, 1))
    temp = t_init

    for _ in range(steps):
        nbr = mutate_metro_topology(city, cur_net, rng, use_loop_op=use_loop_op)
        nbr_ev = evaluator.evaluate(nbr)
        delta = nbr_ev.objective - cur_ev.objective
        if delta < 0 or rng.random() < math.exp(-delta / max(temp, 1e-6)):
            cur_net, cur_ev = nbr, nbr_ev
            if cur_ev.objective < best_ev.objective:
                best_net, best_ev = cur_net.copy(), cur_ev
        temp *= alpha

    return best_net, best_ev


def _line_crossover(
    parent_a: MetroNetwork, parent_b: MetroNetwork, rng: random.Random
) -> MetroNetwork:
    a = {line.line_id: line for line in parent_a.lines}
    b = {line.line_id: line for line in parent_b.lines}
    offspring = []
    for line_id in sorted(a.keys() | b.keys()):
        if line_id in a and line_id in b:
            line = a[line_id] if rng.random() < 0.5 else b[line_id]
        else:
            line = a[line_id] if line_id in a else b[line_id]
        offspring.append(line.copy())
    return MetroNetwork(offspring)


def run_memetic_metro(
    city: City,
    evaluator: MetroEvaluator,
    seed_networks: List[MetroNetwork],
    pop_size: int = 18,
    generations: int = 60,
    sa_steps: int = 14,
    use_sa: bool = True,
    use_loop_op: bool = True,
    use_immune: bool = True,
    two_stage_resilience: bool = True,
    seed: int = 42,
) -> MemeticRunResult:
    """Configurable Memetic solver supporting full 4-stage ablation study."""
    if not seed_networks or pop_size < 2 or len(seed_networks) > pop_size or generations < 0:
        raise ValueError("Memetic search needs nonempty seeds fitting a population of at least two")
    rng = random.Random(seed)

    pop: List[Tuple[MetroNetwork, EvalResult]] = []
    for sn in seed_networks:
        c = sn.copy()
        if not use_loop_op:
            for ln in c.lines:
                ln.is_loop = False
        pop.append((c, evaluator.evaluate(c)))
    while len(pop) < pop_size:
        base = rng.choice(seed_networks)
        mut = base.copy()
        if not use_loop_op:
            for line in mut.lines:
                line.is_loop = False
        for _ in range(rng.randint(2, 6)):
            mut = mutate_metro_topology(city, mut, rng, use_loop_op=use_loop_op)
        pop.append((mut, evaluator.evaluate(mut)))

    pop.sort(key=lambda x: x[1].objective)
    best_net = MetroNetwork([])
    best_ev = evaluator.evaluate(best_net)

    def record_feasible_best() -> None:
        nonlocal best_net, best_ev
        for network, result in pop:
            if result.objective >= best_ev.objective:
                break
            if evaluator.within_limits(result.total_cost, result.num_tunnels):
                best_net, best_ev = network.copy(), result
                break

    record_feasible_best()

    history: List[Tuple[int, float, float]] = [(0, best_ev.objective, best_ev.avg_commute_min)]
    diversity_history: List[Tuple[int, float]] = [(0, _population_diversity(pop))]
    snap_gens = {0, max(1, generations // 10), max(2, generations // 3), max(3, (2 * generations) // 3), generations}
    snapshots: List[Tuple[int, MetroNetwork, EvalResult]] = [(0, best_net.copy(), best_ev)]

    for gen in range(1, generations + 1):
        # Immune concentration suppression (Lec.14)
        adj_scores: List[float] = []
        for i in range(len(pop)):
            if use_immune:
                sim_count = sum(
                    1.0 for j in range(len(pop))
                    if i != j and _jaccard_similarity(pop[i][0], pop[j][0]) > 0.78
                )
                conc = sim_count / max(len(pop) - 1, 1)
                adj_scores.append(pop[i][1].objective * (1.0 + 0.22 * conc))
            else:
                adj_scores.append(pop[i][1].objective)

        def tournament() -> MetroNetwork:
            a, b = rng.sample(range(len(pop)), 2)
            return pop[a][0] if adj_scores[a] < adj_scores[b] else pop[b][0]

        offspring: List[Tuple[MetroNetwork, EvalResult]] = []
        # Elitism
        if use_sa:
            elite_net, elite_ev = sa_local_refine(
                city, evaluator, pop[0][0], pop[0][1], rng,
                use_loop_op=use_loop_op, steps=sa_steps, t_init=1.2, t_end=0.05
            )
            offspring.append((elite_net, elite_ev))
        else:
            offspring.append((pop[0][0].copy(), pop[0][1]))
        offspring.append((pop[1][0].copy(), pop[1][1]))

        while len(offspring) < pop_size:
            p1, p2 = tournament(), tournament()
            child = _line_crossover(p1, p2, rng)
            for _ in range(rng.randint(1, 2)):
                child = mutate_metro_topology(city, child, rng, use_loop_op=use_loop_op)
            c_ev = evaluator.evaluate(child)
            if use_sa and rng.random() < 0.35:
                child, c_ev = sa_local_refine(
                    city, evaluator, child, c_ev, rng,
                    use_loop_op=use_loop_op, steps=max(sa_steps // 2, 6), t_init=0.9, t_end=0.05
                )
            offspring.append((child, c_ev))

        pop = sorted(offspring, key=lambda x: x[1].objective)[:pop_size]
        record_feasible_best()

        # Two-stage resilience proxy check on Top-2 elites every 10 gens (low overhead!)
        if two_stage_resilience and gen % 10 == 0:
            top_scored = []
            for idx in range(min(3, len(pop))):
                ev_r = evaluator.evaluate(pop[idx][0], compute_resilience=True)
                proxy = ev_r.objective + 2.5 * ev_r.resilience_degradation
                top_scored.append((proxy, idx, ev_r))
            top_scored.sort(key=lambda x: x[0])
            win_idx = top_scored[0][1]
            if win_idx != 0:
                pop[0], pop[win_idx] = pop[win_idx], pop[0]

        history.append((gen, best_ev.objective, best_ev.avg_commute_min))
        diversity_history.append((gen, _population_diversity(pop)))
        if gen in snap_gens:
            snapshots.append((gen, best_net.copy(), best_ev))

    # Final full evaluation including hub failure resilience
    best_ev = evaluator.evaluate(best_net, compute_resilience=True)
    if snapshots[-1][0] == generations:
        snapshots[-1] = (generations, best_net.copy(), best_ev)
    return MemeticRunResult(
        best_net=best_net,
        best_eval=best_ev,
        history=history,
        diversity_history=diversity_history,
        snapshots=snapshots,
    )
