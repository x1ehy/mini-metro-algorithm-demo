"""Run and export a comparable group of algorithms on a single city."""

from dataclasses import asdict, dataclass, field
import time

from core.baselines import build_greedy_demand_baseline, build_mst_baseline
from core.city_model import City, create_abstract_city, create_hangzhou_lite_city, create_shanghai_city, create_twin_river_city
from core.evaluator import EvalResult, LINE_COLORS, MetroEvaluator, MetroNetwork
from solvers.aco_metro import run_aco_metro
from solvers.memetic_metro import run_memetic_metro


MAIN_CITIES = ("hangzhou", "twin_river")
CITY_FACTORIES = {"hangzhou": create_hangzhou_lite_city, "twin_river": create_twin_river_city,
                  "shanghai": create_shanghai_city}
CITY_NAMES = {"hangzhou": "杭州钱塘江", "twin_river": "双核跨江城", "shanghai": "上海黄浦江"}
CITY_FACTORIES["hangzhou_abstract"] = create_abstract_city
CITY_NAMES["hangzhou_abstract"] = "杭州抽象算例"
CASE_SEED = 3040
History = list[tuple[int, float, float]]
Snapshots = list[tuple[int, MetroNetwork, EvalResult]]


@dataclass(frozen=True)
class StudyConfig:
    seed: int = CASE_SEED
    lines: int = 4
    ants: int = 16
    iterations: int = 40
    population: int = 18
    generations: int = 55
    sa_steps: int = 14
    feedback: bool = True
    immune: bool = True


@dataclass
class MethodResult:
    key: str
    label: str
    network: MetroNetwork
    result: EvalResult
    seconds: float
    evaluations: int
    history: History = field(default_factory=list)
    snapshots: Snapshots = field(default_factory=list)
    diversity: list[tuple[int, float]] = field(default_factory=list)
    initial_digest: str = ""


class StudyEvaluator(MetroEvaluator):
    def __init__(self, city: City):
        super().__init__(city)
        self.calls = 0

    def evaluate(self, net, compute_resilience=False, failure_station=None):
        self.calls += 1
        return super().evaluate(net, compute_resilience, failure_station)


def fit_to_limits(network: MetroNetwork, evaluator: MetroEvaluator) -> MetroNetwork:
    """Trim an over-limit baseline, preserving as much track as possible at each step."""
    current = network.copy()
    while not evaluator.within_limits(*evaluator.construction(current)):
        options = []
        for index, line in enumerate(current.lines):
            if line.is_loop:
                opened = current.copy()
                opened.lines[index].is_loop = False
                options.append(opened)
            elif len(line.stations) > 2:
                for end in (0, -1):
                    trimmed = current.copy()
                    trimmed.lines[index].stations.pop(end)
                    options.append(trimmed)
            else:
                removed = current.copy()
                removed.lines.pop(index)
                options.append(removed)

        def rank(candidate: MetroNetwork) -> tuple:
            cost, tunnels = evaluator.construction(candidate)
            return (
                max(0, tunnels - evaluator.city.max_tunnels),
                max(0.0, cost - evaluator.city.budget_max),
                -len(candidate.edge_set()),
                cost,
            )

        current = min(options, key=rank)
    return current


def run_study(
    city_key: str, config: StudyConfig, budget: float | None = None, *, steps=False
) -> tuple[StudyEvaluator, int, list[MethodResult]]:
    city = CITY_FACTORIES[city_key]()
    if budget is not None:
        city.budget_max = budget
    evaluator = StudyEvaluator(city)
    methods = []
    baseline_transfers = {}
    for key, label, builder in (
        ("mst", "Kruskal MST", build_mst_baseline),
        ("greedy", "需求贪心", build_greedy_demand_baseline),
    ):
        start = time.perf_counter()
        candidate = builder(city, config.lines)
        network = fit_to_limits(candidate, evaluator)
        result = evaluator.evaluate(network)
        methods.append(MethodResult(key, label, network, result, time.perf_counter() - start, 1))
        if key == "mst":
            reference = result if candidate == network else evaluator.evaluate(candidate)
            baseline_transfers = reference.station_transfers

    start, calls = time.perf_counter(), evaluator.calls
    network, result, history = run_aco_metro(
        city, evaluator, num_lines=config.lines, num_ants=config.ants,
        iterations=config.iterations, seed=config.seed, congestion_feedback=config.feedback,
    )
    methods.append(MethodResult("aco", "拥堵反反馈 ACO" if config.feedback else "ACO（反反馈关闭）",
                                network, result, time.perf_counter() - start, evaluator.calls - calls, history))

    # Reuse the same seed networks. The standard release also keeps the intermediate stages.
    seeds = [method.network for method in methods]
    variants = [("ga", "纯 GA", False, False, False)]
    if steps:
        variants.extend([
            ("sa", "GA + SA", True, False, False),
            ("loop", "再加成环", True, True, False),
        ])
    name = "IM-SA-MA" if config.immune else "SA-MA（免疫关闭）"
    variants.append(("memetic", name, True, True, config.immune))
    for key, label, sa, loop, immune in variants:
        start, calls = time.perf_counter(), evaluator.calls
        run = run_memetic_metro(
            city, evaluator, seeds, pop_size=config.population, generations=config.generations,
            sa_steps=config.sa_steps, use_sa=sa, use_loop_op=loop, use_immune=immune,
            seed=config.seed,
        )
        methods.append(MethodResult(key, label, run.best_net, run.best_eval, time.perf_counter() - start,
                                    evaluator.calls - calls, run.history, run.snapshots, run.diversity_history,
                                    run.initial_digest))
    if len({m.initial_digest for m in methods if m.initial_digest}) != 1:
        raise RuntimeError("Initial populations differ")

    # Use the untrimmed MST to hold the outage constant across budget presets.
    failure_station = max(
        range(city.n),
        key=lambda s: (baseline_transfers[s], sum(city.od[s]) + sum(row[s] for row in city.od)),
    )
    for method in methods:
        method.result = evaluator.evaluate(method.network, failure_station=failure_station)
        if not evaluator.within_limits(method.result.total_cost, method.result.num_tunnels):
            raise ValueError(f"{city.name}: {method.label} returned an infeasible network")
        if method.snapshots:
            generation, _, _ = method.snapshots[-1]
            method.snapshots[-1] = (generation, method.network, method.result)
    return evaluator, failure_station, methods


def export_metrics(network: MetroNetwork, result: EvalResult, evaluator: MetroEvaluator) -> dict:
    return {
        "obj": round(result.objective, 4),
        "commute_min": round(result.avg_commute_min, 4),
        "served_pct": round(result.served_ratio * 100, 4),
        "cost": round(result.total_cost, 4),
        "tunnels": result.num_tunnels,
        "loops": sum(line.is_loop for line in network.lines),
        "overloaded_hubs": result.overloaded_hubs,
        "max_edge_load": round(result.max_edge_load, 4),
        "congestion_penalty": round(result.congestion_penalty, 4),
        "angle_penalty": round(result.sharp_angle_penalty, 4),
        "budget_penalty": round(result.budget_penalty, 4),
        "feasible": evaluator.within_limits(result.total_cost, result.num_tunnels),
    }


def export_network(
    net: MetroNetwork, result: EvalResult, evaluator: MetroEvaluator, failure_measured: bool = False
) -> dict:
    metrics = export_metrics(net, result, evaluator)
    metrics["hub_fail_pct"] = round(result.resilience_degradation * 100, 4) if failure_measured else None
    return {
        "lines": [
            {"id": line.line_id, "stations": line.stations, "loop": line.is_loop}
            for line in net.lines if len(line.stations) >= 2
        ],
        "edges": [
            {"u": u, "v": v, "flow": round(result.edge_flows.get((u, v), 0), 2),
             "river": evaluator.city.crosses_river[u][v]}
            for u, v in sorted(net.edge_set())
        ],
        "transfers": {
            str(station): {"flow": round(flow, 2), "overloaded": flow > evaluator.hub_capacity}
            for station, flow in result.station_transfers.items()
        },
        "metrics": metrics,
    }


def export_study(
    city_key: str, config: StudyConfig, evaluator: MetroEvaluator, failure_station: int,
    methods: list[MethodResult],
) -> dict:
    city = evaluator.city
    return {
        "city": city_key,
        "city_name": CITY_NAMES[city_key],
        "budget": city.budget_max,
        "max_tunnels": city.max_tunnels,
        "capacity": {"track": evaluator.edge_capacity, "hub": evaluator.hub_capacity},
        "failure_station": failure_station,
        "config": asdict(config),
        "river": city.river_polyline,
        "geography": city.geography,
        "stations": [
            {"id": station.id, "name": station.name, "x": station.x, "y": station.y, "type": station.stype}
            for station in city.stations
        ],
        "colors": [color for color, _ in LINE_COLORS],
        "methods": [
            {
                "id": method.key,
                "name": method.label,
                **export_network(method.network, method.result, evaluator, failure_measured=True),
                "initial_digest": method.initial_digest,
                "time_sec": round(method.seconds, 3),
                "evaluations": method.evaluations,
                "history": method.history,
                "diversity": method.diversity,
                "frames": [
                    {"generation": generation, **export_network(
                        net, result, evaluator, failure_measured=index == len(method.snapshots) - 1)}
                    for index, (generation, net, result) in enumerate(method.snapshots)
                ],
            }
            for method in methods
        ],
    }
