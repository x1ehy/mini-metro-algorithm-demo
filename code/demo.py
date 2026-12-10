"""
One-Command Live Demo for《Mini Metro》Intelligent Metro Network Growth Engine.
Usage:
    python3 code/demo.py              # Runs Hangzhou-Lite (28 stations)
    python3 code/demo.py twin         # Runs Twin-River Metropolis (24 stations)
"""
import os
import sys
import time
import webbrowser

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

from core.baselines import build_greedy_demand_baseline, build_mst_baseline
from core.city_model import create_hangzhou_lite_city, create_twin_river_city
from core.evaluator import MetroEvaluator
from solvers.aco_metro import run_aco_metro
from solvers.memetic_metro import run_memetic_metro
from viz.svg_renderer import render_comparison_svg, render_interactive_html


def main() -> None:
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "hangzhou"
    city = create_twin_river_city() if mode.startswith("twin") else create_hangzhou_lite_city()
    ev = MetroEvaluator(city)
    out_dir = os.path.join(CODE_DIR, "outputs")
    os.makedirs(out_dir, exist_ok=True)

    print(f"\n🚇 Mini Metro 智能线网生长引擎 — 快速演示 ({city.name})")
    print(f"   站点数: {city.n} | 预算上限: {city.budget_max} | 过江隧道上限: {city.max_tunnels}\n")

    t0 = time.perf_counter()
    mst_net = build_mst_baseline(city, 4)
    mst_ev = ev.evaluate(mst_net, compute_resilience=True)

    greedy_net = build_greedy_demand_baseline(city, 4)
    greedy_ev = ev.evaluate(greedy_net, compute_resilience=True)

    print("1/3 运行仿生蚁群算法 (Congestion-Aware ACO)...")
    aco_net, aco_ev, _ = run_aco_metro(city, ev, num_lines=4, num_ants=12, iterations=25, seed=42)
    aco_ev = ev.evaluate(aco_net, compute_resilience=True)

    print("2/3 运行免疫混合 Memetic + SA 引擎 (35 代)...")
    mem = run_memetic_metro(
        city, ev, [mst_net, greedy_net, aco_net],
        pop_size=14, generations=35, sa_steps=10,
        use_sa=True, use_loop_op=True, use_immune=True, two_stage_resilience=True, seed=42
    )

    print("3/3 渲染《Mini Metro》高清矢量对比图与交互动画...")
    svg_path = os.path.join(out_dir, f"demo_{mode}_comparison.svg")
    html_path = os.path.join(out_dir, f"demo_{mode}_live.html")
    render_comparison_svg(city, mst_net, mst_ev, mem.best_net, mem.best_eval, mem.history, svg_path)
    snaps = [
        ("Baseline: MST", mst_net, mst_ev),
        ("Baseline: Greedy", greedy_net, greedy_ev),
        ("Bio-ACO", aco_net, aco_ev),
    ] + [(f"IM-SA-MA Gen {g}", n, e) for g, n, e in mem.snapshots]
    render_interactive_html(city, snaps, html_path)

    print("\n" + "=" * 84)
    print(f"{'算法':<22} | {'目标 J(G)':>9} | {'平均通勤':>9} | {'覆盖率':>7} | {'过江隧道':>6} | {'环线':>4} | {'枢纽故障':>7}")
    print("-" * 84)
    for name, net, r in [
        ("Kruskal MST 基线", mst_net, mst_ev),
        ("需求贪心基线", greedy_net, greedy_ev),
        ("仿生蚁群 ACO", aco_net, aco_ev),
        ("免疫混合 IM-SA-MA", mem.best_net, mem.best_eval),
    ]:
        loops = sum(1 for ln in net.lines if ln.is_loop)
        print(
            f"{name:<22} | {r.objective:9.2f} | {r.avg_commute_min:6.2f}min | "
            f"{r.served_ratio*100:6.1f}% | {r.num_tunnels:3d}/{city.max_tunnels:<2d} | {loops:4d} | +{r.resilience_degradation*100:5.1f}%"
        )
    print("=" * 84)
    print(f"✅ 演示完成 (耗时 {time.perf_counter() - t0:.2f}s)")
    print(f"   交互动画 HTML : {html_path}")
    print(f"   矢量对比 SVG  : {svg_path}")

    if "--open" in sys.argv:
        webbrowser.open(f"file://{html_path}")


if __name__ == "__main__":
    main()
