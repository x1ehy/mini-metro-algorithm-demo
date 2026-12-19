"""Compute a quick five-method comparison and write its HTML and SVG."""

import argparse
from pathlib import Path
import time
import webbrowser

from core.study import CITY_FACTORIES, StudyConfig, run_study
from viz.svg_renderer import render_comparison_svg, render_interactive_html


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("city", choices=(*CITY_FACTORIES, "twin"), default="hangzhou", nargs="?")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()

    start = time.perf_counter()
    config = StudyConfig(ants=12, iterations=25, population=14, generations=35, sa_steps=10)
    city_key = "twin_river" if args.city == "twin" else args.city
    evaluator, failure_station, methods = run_study(city_key, config)
    city = evaluator.city
    out_dir = Path(__file__).resolve().parents[1] / "scratch" / "demo"
    out_dir.mkdir(parents=True, exist_ok=True)
    svg = out_dir / f"demo_{args.city}_comparison.svg"
    html = out_dir / f"demo_{args.city}_live.html"

    baseline, best = methods[0], methods[-1]
    render_comparison_svg(city, baseline.network, baseline.result, best.network, best.result, best.history, svg,
                          [generation for generation, _, _ in best.snapshots])
    snapshots = [(method.label, method.network, method.result) for method in methods[:-1]]
    snapshots.extend((f"IM-SA-MA 第 {g} 代", net, ev) for g, net, ev in best.snapshots)
    render_interactive_html(city, snapshots, html)

    print(f"{city.name} · 预算 {city.budget_max:g} · 跨江区段上限 {city.max_tunnels} · 关站 {city.stations[failure_station].name}")
    print("方法 | J(G) | 通勤(min) | 需求覆盖率 | 造价 | 跨江区段 | 关站增幅")
    for method in methods:
        ev = method.result
        print(f"{method.label} | {ev.objective:.2f} | {ev.avg_commute_min:.2f} | {ev.served_ratio:.1%} | "
              f"{ev.total_cost:.1f} | {ev.num_tunnels} / {city.max_tunnels} | {ev.resilience_degradation:+.1%}")
    print(f"完成，耗时 {time.perf_counter() - start:.2f} 秒")
    print(html)
    print(svg)
    if args.open:
        webbrowser.open(html.as_uri())


if __name__ == "__main__":
    main()
