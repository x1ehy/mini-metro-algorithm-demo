"""
Automated Full Benchmark Suite (4 Core Experiments) for Mini Metro Intelligent Network Engine.
100% Pure Python Standard Library — ZERO external algorithm or plotting packages required!

Experiments:
  Exp 1: Sparse Handwritten-Heap Dijkstra O(N*E log V) vs Floyd-Warshall O(V^3) Complexity Scaling
  Exp 2: NP-Hard Exact Limit — Branch & Bound vs MST / Greedy / ACO / IM-SA-MA on N=6..9 Mini Cities
  Exp 3: Multi-Algorithm Comparison on Hangzhou-Lite (28 stations) & Twin-River Metropolis (24 stations)
  Exp 4: 4-Stage Ablation Study (GA -> GA+SA -> GA+SA+Loop -> Full IM-SA-MA) + Immune Diversity Tracking
"""
import json
import os
import sys
import time

# Allow running from repo root or code/
CODE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

from core.baselines import build_greedy_demand_baseline, build_mst_baseline
from core.city_model import (
    create_hangzhou_lite_city,
    create_mini_exact_city,
    create_synthetic_city,
    create_twin_river_city,
)
from core.evaluator import MetroEvaluator
from solvers.aco_metro import run_aco_metro
from solvers.branch_bound import solve_branch_and_bound
from solvers.memetic_metro import run_memetic_metro
from viz.svg_renderer import (
    render_ablation_svg,
    render_comparison_svg,
    render_complexity_svg,
    render_interactive_html,
)


def run_exp1_complexity(out_dir: str) -> list:
    print("\n" + "=" * 80)
    print("EXP 1: Sparse Handwritten-Heap Dijkstra O(N*E log V) vs Floyd-Warshall O(V^3)")
    print("=" * 80)
    records = []
    for n_st in (16, 28, 42, 56):
        city = create_synthetic_city(n_st, seed=100 + n_st)
        ev = MetroEvaluator(city)
        net = build_mst_baseline(city, num_lines=max(4, n_st // 8))
        _, _, v_exp = ev._build_expanded_graph(net)

        # Correctness check
        d_mat = ev.sparse_dijkstra_all_pairs(net)
        f_mat = ev.floyd_all_pairs(net)
        max_err = max(
            abs(d_mat[i][j] - f_mat[i][j])
            for i in range(n_st)
            for j in range(n_st)
            if d_mat[i][j] < 1e12 and f_mat[i][j] < 1e12
        )

        reps_d = 12 if n_st <= 30 else 5
        t0 = time.perf_counter()
        for _ in range(reps_d):
            ev.sparse_dijkstra_all_pairs(net)
        ms_d = (time.perf_counter() - t0) * 1000.0 / reps_d

        reps_f = 5 if n_st <= 30 else 2
        t0 = time.perf_counter()
        for _ in range(reps_f):
            ev.floyd_all_pairs(net)
        ms_f = (time.perf_counter() - t0) * 1000.0 / reps_f

        speedup = ms_f / max(ms_d, 1e-6)
        print(
            f"  N={n_st:2d} (V_expanded={v_exp:3d}) | Dijkstra={ms_d:6.2f} ms | "
            f"Floyd={ms_f:7.2f} ms | Speedup={speedup:5.2f}x | MaxErr={max_err:.1e}"
        )
        records.append((n_st, v_exp, round(ms_d, 2), round(ms_f, 2)))

    render_complexity_svg(records, os.path.join(out_dir, "exp1_complexity.svg"))
    return records


def run_exp2_exact_bnb() -> list:
    print("\n" + "=" * 80)
    print("EXP 2: NP-Hard Exact Limit — Branch & Bound vs Heuristics on Mini Cities (N=6..9)")
    print("=" * 80)
    rows = []
    for n_st in (6, 7, 8, 9):
        city = create_mini_exact_city(n_st, seed=10 + n_st)
        ev = MetroEvaluator(city)
        mst_net = build_mst_baseline(city, num_lines=2)
        mst_ev = ev.evaluate(mst_net)

        bnb = solve_branch_and_bound(city, ev, mst_net, max_lines=2, time_limit_sec=2.5)
        aco_net, aco_ev, _ = run_aco_metro(city, ev, num_lines=2, num_ants=10, iterations=25, seed=42)
        mem = run_memetic_metro(
            city, ev, [mst_net], pop_size=12, generations=25, sa_steps=10, seed=42
        )

        gap_mst = (mst_ev.objective - bnb.best_eval.objective) / bnb.best_eval.objective * 100.0
        gap_mem = (mem.best_eval.objective - bnb.best_eval.objective) / bnb.best_eval.objective * 100.0
        status = "TIMEOUT(2.5s)" if bnb.timed_out else f"{bnb.runtime_sec*1000:.0f}ms"
        print(
            f"  N={n_st} | B&B Obj={bnb.best_eval.objective:5.2f} ({status}, nodes={bnb.nodes_explored:5d}, pruned={bnb.nodes_pruned:5d}) | "
            f"MST={mst_ev.objective:5.2f} (+{gap_mst:4.1f}%) | ACO={aco_ev.objective:5.2f} | IM-SA-MA={mem.best_eval.objective:5.2f} ({gap_mem:+4.1f}%)"
        )
        rows.append(
            {
                "n": n_st,
                "bnb_obj": round(bnb.best_eval.objective, 2),
                "bnb_nodes": bnb.nodes_explored,
                "bnb_pruned": bnb.nodes_pruned,
                "bnb_time_ms": round(bnb.runtime_sec * 1000.0, 1),
                "bnb_timeout": bnb.timed_out,
                "mst_obj": round(mst_ev.objective, 2),
                "aco_obj": round(aco_ev.objective, 2),
                "memetic_obj": round(mem.best_eval.objective, 2),
            }
        )
    return rows


def run_exp3_cities(out_dir: str, pre_dir: str) -> dict:
    print("\n" + "=" * 80)
    print("EXP 3: Multi-Algorithm Comparison on Hangzhou-Lite (28st) & Twin-River (24st)")
    print("=" * 80)
    summary = {}
    for key, city in [
        ("hangzhou", create_hangzhou_lite_city()),
        ("twin_river", create_twin_river_city()),
    ]:
        ev = MetroEvaluator(city)
        print(f"\n--- City: {city.name} (Budget={city.budget_max}, MaxTunnels={city.max_tunnels}) ---")

        t0 = time.perf_counter()
        mst_net = build_mst_baseline(city, num_lines=4)
        mst_ev = ev.evaluate(mst_net, compute_resilience=True)
        t_mst = time.perf_counter() - t0

        t0 = time.perf_counter()
        greedy_net = build_greedy_demand_baseline(city, num_lines=4)
        greedy_ev = ev.evaluate(greedy_net, compute_resilience=True)
        t_greedy = time.perf_counter() - t0

        t0 = time.perf_counter()
        aco_net, aco_ev, _ = run_aco_metro(city, ev, num_lines=4, num_ants=16, iterations=40, seed=42)
        aco_ev = ev.evaluate(aco_net, compute_resilience=True)
        t_aco = time.perf_counter() - t0

        t0 = time.perf_counter()
        ga_res = run_memetic_metro(
            city, ev, [mst_net, greedy_net],
            pop_size=16, generations=50, sa_steps=0,
            use_sa=False, use_loop_op=False, use_immune=False, two_stage_resilience=False, seed=42
        )
        t_ga = time.perf_counter() - t0

        t0 = time.perf_counter()
        mem_res = run_memetic_metro(
            city, ev, [mst_net, greedy_net, aco_net],
            pop_size=18, generations=55, sa_steps=14,
            use_sa=True, use_loop_op=True, use_immune=True, two_stage_resilience=True, seed=42
        )
        t_mem = time.perf_counter() - t0

        city_rows = []
        print(f"  {'Algorithm':<24} | {'Obj':>6} | {'Commute':>8} | {'Served':>6} | {'Cost':>6} | {'Tunn':>4} | {'Loop':>4} | {'HubFail':>7} | {'Time':>6}")
        print("  " + "-" * 94)
        for name, net, res_ev, dt in [
            ("Kruskal MST (Lec.8)", mst_net, mst_ev, t_mst),
            ("Greedy Demand (Lec.8)", greedy_net, greedy_ev, t_greedy),
            ("Congestion ACO (Lec.13)", aco_net, aco_ev, t_aco),
            ("Pure GA (Lec.12)", ga_res.best_net, ga_res.best_eval, t_ga),
            ("IM-SA-MA (Ours)", mem_res.best_net, mem_res.best_eval, t_mem),
        ]:
            loops = sum(1 for ln in net.lines if ln.is_loop)
            print(
                f"  {name:<24} | {res_ev.objective:6.2f} | {res_ev.avg_commute_min:5.2f}min | "
                f"{res_ev.served_ratio*100:5.1f}% | {res_ev.total_cost:6.1f} | "
                f"{res_ev.num_tunnels:2d}/{city.max_tunnels:<1d} | {loops:4d} | +{res_ev.resilience_degradation*100:5.1f}% | {dt:5.2f}s"
            )
            city_rows.append(
                {
                    "alg": name,
                    "obj": round(res_ev.objective, 2),
                    "commute_min": round(res_ev.avg_commute_min, 2),
                    "served_pct": round(res_ev.served_ratio * 100.0, 1),
                    "cost": round(res_ev.total_cost, 1),
                    "tunnels": res_ev.num_tunnels,
                    "loops": loops,
                    "overloaded_hubs": res_ev.overloaded_hubs,
                    "hub_fail_pct": round(res_ev.resilience_degradation * 100.0, 1),
                    "time_sec": round(dt, 2),
                }
            )
        summary[key] = city_rows

        render_comparison_svg(
            city, mst_net, mst_ev, mem_res.best_net, mem_res.best_eval,
            mem_res.history, os.path.join(out_dir, f"exp3_{key}_comparison.svg")
        )
        if key == "hangzhou":
            html_snaps = [
                ("Baseline: Kruskal MST", mst_net, mst_ev),
                ("Baseline: Greedy", greedy_net, greedy_ev),
                ("Bio-ACO (Lec.13)", aco_net, aco_ev),
            ] + [(f"IM-SA-MA Gen {g}", n, e) for g, n, e in mem_res.snapshots]
            render_interactive_html(city, html_snaps, os.path.join(out_dir, "mini_metro_demo.html"))
            render_interactive_html(city, html_snaps, os.path.join(pre_dir, "mini_metro_demo.html"))

    return summary


def run_exp4_ablation(out_dir: str) -> list:
    print("\n" + "=" * 80)
    print("EXP 4: 4-Stage Ablation Study on Hangzhou-Lite (GA -> +SA -> +Loop -> +Immune)")
    print("=" * 80)
    city = create_hangzhou_lite_city()
    ev = MetroEvaluator(city)
    seeds = [build_mst_baseline(city, 4), build_greedy_demand_baseline(city, 4)]

    configs = [
        ("1. Pure GA", "#94A3B8", False, False, False),
        ("2. GA + SA Local", "#F4A261", True, False, False),
        ("3. GA + SA + LoopOp", "#2A9D8F", True, True, False),
        ("4. Full IM-SA-MA (+Immune)", "#1D70B8", True, True, True),
    ]
    curves = []
    ablation_rows = []
    div_no_imm = []
    div_with_imm = []

    for label, color, use_sa, use_loop, use_imm in configs:
        res = run_memetic_metro(
            city, ev, seeds,
            pop_size=16, generations=45, sa_steps=12,
            use_sa=use_sa, use_loop_op=use_loop, use_immune=use_imm,
            two_stage_resilience=use_imm, seed=42
        )
        loops = sum(1 for ln in res.best_net.lines if ln.is_loop)
        final_div = res.diversity_history[-1][1]
        print(
            f"  {label:<28} | Obj={res.best_eval.objective:6.2f} | Commute={res.best_eval.avg_commute_min:5.2f}min | "
            f"Served={res.best_eval.served_ratio*100:5.1f}% | Loops={loops} | FinalDiv={final_div:.3f}"
        )
        curves.append((label, color, res.history))
        if use_sa and use_loop and not use_imm:
            div_no_imm = res.diversity_history
        if use_imm:
            div_with_imm = res.diversity_history
        ablation_rows.append(
            {
                "variant": label,
                "obj": round(res.best_eval.objective, 2),
                "commute_min": round(res.best_eval.avg_commute_min, 2),
                "served_pct": round(res.best_eval.served_ratio * 100.0, 1),
                "loops": loops,
                "final_diversity": round(final_div, 3),
            }
        )

    render_ablation_svg(curves, div_no_imm, div_with_imm, os.path.join(out_dir, "exp4_ablation.svg"))
    return ablation_rows


def main() -> None:
    out_dir = os.path.join(CODE_DIR, "outputs")
    pre_dir = os.path.abspath(os.path.join(CODE_DIR, "..", "pre"))
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(pre_dir, exist_ok=True)

    t_all = time.perf_counter()
    results = {
        "exp1_complexity": run_exp1_complexity(out_dir),
        "exp2_bnb": run_exp2_exact_bnb(),
        "exp3_cities": run_exp3_cities(out_dir, pre_dir),
        "exp4_ablation": run_exp4_ablation(out_dir),
    }
    with open(os.path.join(out_dir, "benchmark_results.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print(f"\nAll 4 benchmarks completed in {time.perf_counter() - t_all:.1f}s!")
    print(f"Charts & JSON saved to : {out_dir}")
    print(f"Presentation Demo HTML : {os.path.join(pre_dir, 'mini_metro_demo.html')}")


if __name__ == "__main__":
    main()
