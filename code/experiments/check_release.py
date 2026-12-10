"""Validate the published data, figures, and offline page together."""

import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from core.evaluator import MetroEvaluator, MetroLine, MetroNetwork
from core.study import CITY_FACTORIES
from lab import DATA_PATH, PAGE_PATH


def main() -> None:
    study = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    benchmark = json.loads((DATA_PATH.parent / "benchmark_results.json").read_text(encoding="utf-8"))
    page = PAGE_PATH.read_text(encoding="utf-8")
    embedded = re.search(r'<script id="dataset" type="application/json">(.*?)</script>', page, re.S)
    assert embedded and json.loads(embedded.group(1)) == study, "Build the offline page from the current data"

    reviewed = 0
    outages = {}
    for case in study["cases"]:
        city = CITY_FACTORIES[case["city"]]()
        city.budget_max = case["budget"]
        evaluator = MetroEvaluator(city)
        outage = case["failure_station"]
        outages.setdefault(case["city"], set()).add(outage)
        for method in case["methods"]:
            for frame in [method, *method["frames"]]:
                net = MetroNetwork([MetroLine(line["id"], line["stations"], line["loop"]) for line in frame["lines"]])
                result = evaluator.evaluate(net, failure_station=outage)
                metrics = frame["metrics"]
                assert metrics["feasible"] and evaluator.within_limits(result.total_cost, result.num_tunnels)
                assert abs(result.objective - metrics["obj"]) <= 5.1e-5, "Objective is stale"
                assert abs(result.avg_commute_min - metrics["commute_min"]) <= 5.1e-5
                assert abs(result.total_cost - metrics["cost"]) <= 5.1e-5
                assert result.num_tunnels == metrics["tunnels"]
                if metrics["hub_fail_pct"] is not None:
                    assert abs(result.resilience_degradation * 100 - metrics["hub_fail_pct"]) <= 5.1e-5
                reviewed += 1
        if case["preset"] == case["mechanism"] == "standard":
            rows = benchmark["exp3_cities"][case["city"]]
            for method, row in zip(case["methods"], rows, strict=True):
                assert method["id"] == row["id"]
                assert all(row[key] == value for key, value in method["metrics"].items())
                assert row["time_sec"] == method["time_sec"]

    assert all(len(stations) == 1 for stations in outages.values()), "Use the same outage across budget presets"
    for path in DATA_PATH.parent.glob("*.svg"):
        assert ElementTree.parse(path).getroot().tag.endswith("}svg"), path
    print(f"Verified {reviewed} networks, {len(study['cases'])} cases, embedded data and backup SVGs.")


if __name__ == "__main__":
    main()
