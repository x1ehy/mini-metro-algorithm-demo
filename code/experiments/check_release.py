"""Validate the published data, figures, and offline page together."""

import json
from dataclasses import asdict
from tempfile import TemporaryDirectory
from itertools import pairwise
from math import isclose
from pathlib import Path
import sys
from xml.etree import ElementTree

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from core.evaluator import EvalResult, MetroEvaluator, MetroLine, MetroNetwork
from core.study import CITY_FACTORIES, CITY_NAMES, MAIN_CITIES, export_network
from core.study import CASE_SEED
from experiments.run_benchmarks import (
    REPORT_PATH, render_report, stage_methods, standard_cases, render_cached_case, render_ablation_svg
)
from lab import DATA_PATH, PAGE_PATH, load_page_data, render_page, study_settings


def check_routes(evaluator: MetroEvaluator, net: MetroNetwork, result: EvalResult) -> None:
    """Reconcile shortest paths, mode choice and passenger-minutes from track flows."""
    city = evaluator.city
    dijkstra = evaluator.sparse_dijkstra_all_pairs(net)
    floyd = evaluator.floyd_all_pairs(net)
    served = road_minutes = rail_minutes = 0.0
    for i in range(city.n):
        for j in range(city.n):
            assert isclose(dijkstra[i][j], floyd[i][j], abs_tol=1e-9), (city.name, i, j)
            demand = city.od[i][j]
            if floyd[i][j] < evaluator.fallback_time[i][j]:
                served += demand
                rail_minutes += demand * floyd[i][j]
            else:
                road_minutes += demand * evaluator.fallback_time[i][j]

    track_minutes = sum(
        flow * (city.dist[u][v] / evaluator.metro_speed + evaluator.dwell_time)
        for (u, v), flow in result.edge_flows.items()
    )
    station_minutes = (served + sum(result.station_transfers.values())) * evaluator.transfer_penalty
    assert isclose(rail_minutes, track_minutes + station_minutes, abs_tol=1e-8), "Check flows and transfers"
    assert isclose(result.avg_commute_min, (rail_minutes + road_minutes) / city.total_demand)
    assert isclose(result.served_ratio, served / city.total_demand)


def main() -> None:
    study = load_page_data()
    assert PAGE_PATH.read_text(encoding="utf-8") == render_page(study), "Rebuild pre/index.html"
    report = REPORT_PATH.read_text(encoding="utf-8")
    assert render_report(report, study) == report and str(CASE_SEED) in report
    expected = [(k,p,m,asdict(cfg),b) for k in MAIN_CITIES for p,m,cfg,b in study_settings(k)]
    assert [(c["city"],c["preset"],c["mechanism"],c["config"],c["budget"]) for c in study["cases"]] == expected
    standard=standard_cases(study)
    stages=stage_methods(standard['hangzhou'])
    assert [m['id'] for m in stages]==['ga','sa','loop','memetic']
    assert len({m['initial_digest'] for m in stages})==1 and stages[0]['initial_digest']
    for i,m in enumerate(stages):
        assert m['switches']==dict(sa=i>=1,loop=i>=2,immune=i>=3)
        assert len(m['diversity'])==len(m['history'])==56
        assert m['diversity'][0]==stages[0]['diversity'][0] and m['history'][0]==stages[0]['history'][0]
        if i:
            assert isclose(m['gain_pct'],100*(1-m['history'][-1][1]/stages[i-1]['history'][-1][1]))
    with TemporaryDirectory() as tmp:
        for key,case in standard.items():
            render_cached_case(key,case,Path(tmp))
            j0,j1=[m['history'][-1][1] for m in case['methods'][-2:]]
            assert f"{100*(1-j1/j0):.2f}%" in report
        render_ablation_svg(stages,CASE_SEED,Path(tmp)/"exp4_ablation.svg")
        for f in Path(tmp).glob('*.svg'):
            assert f.read_text(encoding='utf-8')==(DATA_PATH.parent/f.name).read_text(encoding='utf-8')
            assert str(CASE_SEED) in f.read_text(encoding='utf-8')
    reviewed = 0
    outages = {}
    all_cases = study["cases"] + study["examples"]
    for case in all_cases:
        assert case['config']['seed']==CASE_SEED
        assert len({m['initial_digest'] for m in case['methods'] if m['frames']})==1
        city = CITY_FACTORIES[case["city"]]()
        assert (case["max_tunnels"], case["city_name"]) == (city.max_tunnels, CITY_NAMES[case["city"]])
        assert [m["id"] for m in case["methods"]] == ["mst", "greedy", "aco", "ga", "memetic"]
        city.budget_max = case["budget"]
        evaluator = MetroEvaluator(city)
        assert len(case["stations"]) == city.n
        for anchor, station in zip(case["stations"], city.stations, strict=True):
            assert (anchor["id"], anchor["name"], anchor["x"], anchor["y"]) == (
                station.id, station.name, station.x, station.y
            ), "Map coordinates are stale"
        assert case["geography"] == json.loads(json.dumps(city.geography)), "Map geography is stale"
        assert case["river"] == json.loads(json.dumps(city.river_polyline)), "River geometry is stale"
        outage = case["failure_station"]
        outages.setdefault(case["city"], set()).add(outage)
        for method in case["methods"]+case.get("steps",[]):
            history = {iteration: objective for iteration, objective, _ in method["history"]}
            assert all(a[0] < b[0] and a[1] >= b[1] for a, b in pairwise(method["history"]))
            frames = method["frames"]
            if frames:
                assert frames[0]["generation"] == 0
                assert frames[-1]["generation"] == case["config"]["generations"]
                assert all(a["generation"] < b["generation"] for a, b in pairwise(frames))
                assert all(frames[-1][key] == method[key] for key in ("lines", "metrics", "edges", "transfers"))
                for frame in frames:
                    assert abs(history[frame["generation"]] - frame["metrics"]["obj"]) <= 5.1e-5
            if history:
                assert abs(method["history"][-1][1] - method["metrics"]["obj"]) <= 5.1e-5
            for frame in [method, *method["frames"]]:
                net = MetroNetwork([MetroLine(line["id"], line["stations"], line["loop"]) for line in frame["lines"]])
                assert len({line.line_id for line in net.lines}) == len(net.lines)
                assert all(len(line.stations) == len(set(line.stations)) >= 2 for line in net.lines)
                result = evaluator.evaluate(net, failure_station=outage)
                check_routes(evaluator, net, result)
                metrics = frame["metrics"]
                assert metrics["feasible"] and evaluator.within_limits(result.total_cost, result.num_tunnels)
                measured = frame.get("generation", case["config"]["generations"]) == case["config"]["generations"]
                expected = export_network(net, result, evaluator, failure_measured=measured)
                assert all(frame[key] == value for key, value in expected.items()), "Stale metrics or passenger flow"
                reviewed += 1
    assert all(len(stations) == 1 for stations in outages.values()), "Use the same outage across budget presets"
    formal_cities = {case["city"] for case in study["cases"]}
    for example in study["examples"]:
        assert example["archived_from"] and example["city"] not in formal_cities
        assert len(example["stations"]) == 28 and len(example["methods"]) == 5
    for path in DATA_PATH.parent.glob("*.svg"):
        assert ElementTree.parse(path).getroot().tag.endswith("}svg"), path
    print(f"Verified {reviewed} networks, {len(all_cases)} cases including the abstract map, report and SVGs.")


if __name__ == "__main__":
    main()
