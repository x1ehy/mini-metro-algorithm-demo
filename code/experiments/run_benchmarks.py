"""Four benchmark groups and release tables for Mini Metro."""

import argparse
from dataclasses import asdict, replace
from itertools import permutations, product
import json
from pathlib import Path
import platform
from statistics import mean, stdev
import sys
import time

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from core.baselines import build_greedy_demand_baseline, build_mst_baseline
from core.city_model import create_hangzhou_lite_city, create_mini_exact_city, create_synthetic_city
from core.evaluator import MetroEvaluator, MetroLine, MetroNetwork
from core.study import CITY_FACTORIES, StudyConfig, export_metrics, export_study, fit_to_limits, run_study
from lab import DATA_PATH, write_file
from solvers.aco_metro import run_aco_metro
from solvers.branch_bound import solve_branch_and_bound
from solvers.memetic_metro import run_memetic_metro
from viz.svg_renderer import render_ablation_svg, render_comparison_svg, render_complexity_svg


OUT_DIR = CODE_DIR / "outputs"
REPORT_PATH = OUT_DIR / "README.md"


def run_exp1_complexity(out_dir: Path) -> list:
    records = []
    for n in (16, 28, 42, 56):
        city = create_synthetic_city(n, seed=100 + n)
        evaluator = MetroEvaluator(city)
        network = build_mst_baseline(city, num_lines=max(4, n // 8))
        _, _, expanded = evaluator._build_expanded_graph(network)
        dijkstra = evaluator.sparse_dijkstra_all_pairs(network)
        floyd = evaluator.floyd_all_pairs(network)
        pairs = [
            (dijkstra[i][j], floyd[i][j])
            for i in range(n)
            for j in range(n)
        ]
        if any((d < 1e12) != (f < 1e12) for d, f in pairs):
            raise AssertionError("Dijkstra/Floyd reachability disagreement")
        max_error = max(abs(d - f) for d, f in pairs if d < 1e12)
        if max_error > 1e-9:
            raise AssertionError("Dijkstra/Floyd distance disagreement")

        timings = []
        for shortest in (evaluator.sparse_dijkstra_all_pairs, evaluator.floyd_all_pairs):
            start = time.perf_counter()
            for _ in range(8):
                shortest(network)
            timings.append((time.perf_counter() - start) * 1000 / 8)
        records.append({"n": n, "expanded": expanded,
                        "dijkstra_ms": round(timings[0], 4), "floyd_ms": round(timings[1], 4),
                        "max_error": max_error})
        print(f"  N={n} V={expanded} max_error={max_error:.2g}", flush=True)
    render_complexity_svg(
        [(r["n"], r["expanded"], r["dijkstra_ms"], r["floyd_ms"]) for r in records],
        out_dir / "exp1_complexity.svg",
    )
    return records


def exhaustive_open_lines(evaluator: MetroEvaluator) -> tuple[float, int]:
    """Independent oracle: enumerate every ordered encoding of up to two paths."""
    n = evaluator.city.n
    paths = [
        path for length in range(2, n + 1)
        for path in permutations(range(n), length)
    ]
    best = evaluator.evaluate(MetroNetwork([])).objective
    feasible_count = 1
    for count in (1, 2):
        for choices in product(paths, repeat=count):
            net = MetroNetwork([MetroLine(i, list(path)) for i, path in enumerate(choices)])
            if evaluator.within_limits(*evaluator.construction(net)):
                best = min(best, evaluator.evaluate(net).objective)
                feasible_count += 1
    return best, feasible_count


def run_exp2_search() -> dict:
    city = create_mini_exact_city(4, seed=14)
    evaluator = MetroEvaluator(city)
    tiny = solve_branch_and_bound(
        city, evaluator, build_mst_baseline(city, 2), max_lines=2, time_limit_sec=10, complete=True
    )
    oracle, feasible_count = exhaustive_open_lines(evaluator)
    if tiny.timed_out or abs(tiny.best_eval.objective - oracle) > 1e-8:
        raise AssertionError("Complete branch and bound disagrees with the independent oracle")
    print(f"  N=4 exact comparison passed: {oracle:.4f}", flush=True)
    exact = {"n": 4, "bnb_obj": round(tiny.best_eval.objective, 5), "oracle_obj": round(oracle, 5),
             "oracle_feasible_networks": feasible_count, "bnb_nodes": tiny.nodes_explored,
             "bnb_pruned": tiny.nodes_pruned, "domain": "at most two simple open lines"}
    larger = []
    for n in (6, 7, 8, 9):
        city = create_mini_exact_city(n, seed=10 + n)
        evaluator = MetroEvaluator(city)
        mst = fit_to_limits(build_mst_baseline(city, 2), evaluator)
        branch = solve_branch_and_bound(city, evaluator, mst, max_lines=2, time_limit_sec=2.5)
        aco, aco_eval, _ = run_aco_metro(city, evaluator, num_lines=2, num_ants=10, iterations=25)
        memetic = run_memetic_metro(city, evaluator, [mst, aco], pop_size=12, generations=25, sa_steps=10)
        larger.append({
            "n": n, "bnb_obj": round(branch.best_eval.objective, 4), "bnb_nodes": branch.nodes_explored,
            "bnb_pruned": branch.nodes_pruned, "bnb_time_ms": round(branch.runtime_sec * 1000, 2),
            "bnb_timeout": branch.timed_out, "aco_obj": round(aco_eval.objective, 4),
            "memetic_obj": round(memetic.best_eval.objective, 4),
        })
        print(f"  N={n} restricted, timeout={branch.timed_out}", flush=True)
    return {"exact_oracle": exact, "restricted": larger,
            "restriction": "at most two open lines, first start up to 3, extensions up to 4, length up to 6"}


def standard_cases(dataset: dict) -> dict:
    return {
        item["city"]: item for item in dataset["cases"]
        if item["preset"] == item["mechanism"] == "standard"
    }


def render_cached_case(city_key: str, cached: dict, out_dir: Path) -> None:
    city = CITY_FACTORIES[city_key]()
    city.budget_max = cached["budget"]
    evaluator = MetroEvaluator(city)
    networks = []
    methods = {method["id"]: method for method in cached["methods"]}
    for method_key in ("mst", "memetic"):
        item = methods[method_key]
        network = MetroNetwork([MetroLine(line["id"], line["stations"], line["loop"]) for line in item["lines"]])
        result = evaluator.evaluate(network, failure_station=cached["failure_station"])
        if abs(result.objective - item["metrics"]["obj"]) > 5.1e-5:
            raise ValueError("Release dataset is stale; regenerate study_results.json first.")
        networks.extend((network, result))
    render_comparison_svg(city, *networks, methods["memetic"]["history"],
                          out_dir / f"exp3_{city_key}_comparison.svg",
                          [frame["generation"] for frame in methods["memetic"]["frames"]])


def summary_rows(case: dict) -> list:
    return [
        {"id": method["id"], "alg": method["name"], **method["metrics"],
         "time_sec": method["time_sec"], "evaluations": method["evaluations"]}
        for method in case["methods"]
    ]


def run_exp3_cities(dataset: dict, seeds: list[int], out_dir: Path) -> tuple[dict, dict]:
    standard = standard_cases(dataset)
    current, repeated = {}, {}
    metrics = ("obj", "commute_min", "served_pct", "hub_fail_pct", "time_sec", "evaluations")
    for key, cached in standard.items():
        render_cached_case(key, cached, out_dir)
        current[key] = summary_rows(cached)
        config = StudyConfig(**cached["config"])
        trials = {}
        for seed in seeds:
            if seed == config.seed:
                case = cached
            else:
                settings = replace(config, seed=seed)
                case = export_study(key, settings, *run_study(key, settings, cached["budget"]))
            trials[str(seed)] = summary_rows(case)
            print(f"  {key} seed={seed}", flush=True)
        statistics = {}
        for index, method in enumerate(current[key]):
            observations = [trial[index] for trial in trials.values()]
            statistics[method["id"]] = {
                field: {"mean": round(mean(row[field] for row in observations), 4),
                        "sd": round(stdev(row[field] for row in observations), 4) if len(observations) > 1 else None}
                for field in metrics
            }
        repeated[key] = {"case": cached["city_name"], "settings": asdict(config),
                         "failure_station": cached["stations"][cached["failure_station"]]["name"],
                         "trials": trials, "summary": statistics}
    return current, repeated


def run_exp4_ablation(out_dir: Path, config: StudyConfig, seeds: list[int]) -> dict:
    city = create_hangzhou_lite_city()
    evaluator = MetroEvaluator(city)
    mst = fit_to_limits(build_mst_baseline(city, config.lines), evaluator)
    greedy = fit_to_limits(build_greedy_demand_baseline(city, config.lines), evaluator)
    names = ("纯 GA", "GA + SA", "GA + SA + 成环", "GA + SA + 成环 + 免疫")
    colors = ("#637780", "#166579", "#a86f0c", "#1d4679")
    trials = {}
    curve_runs = [[] for _ in names]
    div_runs = [[] for _ in names]
    for seed in seeds:
        aco, _, _ = run_aco_metro(
            city, evaluator, num_lines=config.lines, num_ants=config.ants, iterations=config.iterations, seed=seed
        )
        seed_nets = [mst, greedy, aco]
        rows = []
        for index, name in enumerate(names):
            run = run_memetic_metro(
                city, evaluator, seed_nets, pop_size=config.population, generations=config.generations,
                sa_steps=config.sa_steps, use_sa=index >= 1, use_loop_op=index >= 2,
                use_immune=index == 3, two_stage_resilience=False, seed=seed,
            )
            row = {
                "variant": name,
                **export_metrics(run.best_net, run.best_eval, evaluator),
                "final_diversity": round(run.diversity_history[-1][1], 4),
                "mean_diversity": round(mean(div for _, div in run.diversity_history), 4),
            }
            rows.append(row)
            curve_runs[index].append(run.history)
            div_runs[index].append(run.diversity_history)
        trials[str(seed)] = rows
        print(
            f"  seed={seed}: " + ", ".join(f"{r['variant']}={r['obj']:.2f}" for r in rows),
            flush=True,
        )

    summary = []
    avg_curves = []
    avg_divs = []
    for index, name in enumerate(names):
        observations = [trials[str(seed)][index] for seed in seeds]
        summary.append({
            "variant": name,
            "obj_mean": round(mean(row["obj"] for row in observations), 4),
            "obj_sd": round(stdev(row["obj"] for row in observations), 4) if len(observations) > 1 else None,
            "commute_mean": round(mean(row["commute_min"] for row in observations), 4),
            "served_mean": round(mean(row["served_pct"] for row in observations), 4),
            "congestion_mean": round(mean(row["congestion_penalty"] for row in observations), 4),
            "final_diversity_mean": round(mean(row["final_diversity"] for row in observations), 4),
            "mean_diversity_mean": round(mean(row["mean_diversity"] for row in observations), 4),
        })
        avg_curve = [
            (
                curve_runs[index][0][g][0],
                mean(run[g][1] for run in curve_runs[index]),
                mean(run[g][2] for run in curve_runs[index]),
            )
            for g in range(len(curve_runs[index][0]))
        ]
        avg_div = [
            (
                div_runs[index][0][g][0],
                mean(run[g][1] for run in div_runs[index]),
            )
            for g in range(len(div_runs[index][0]))
        ]
        avg_curves.append((name, colors[index], avg_curve))
        avg_divs.append(avg_div)

    render_ablation_svg(avg_curves, avg_divs[2], avg_divs[3], out_dir / "exp4_ablation.svg")
    default_key = str(config.seed) if str(config.seed) in trials else str(seeds[0])
    return {
        "seed": config.seed,
        "seeds": seeds,
        "generations": config.generations,
        "population": config.population,
        "resilience_reorder": False,
        "rows": trials[default_key],
        "trials": trials,
        "summary": summary,
    }


def render_report(data: dict) -> str:
    exact = data["exp2_bnb"]["exact_oracle"]
    lines = [
        "# Mini Metro 实验数据与图表", "",
        "本页由实验脚本生成。双城样例表和离线实验室取自同一批标准预算数据。",
        "杭州采用地铁站地理锚点及钱塘江中心线。客流、造价和线路均为实验模型。 [杭州地理数据](../data/README.md)",
        "方法与结论见 [第三版实验报告](../../report/实验报告.md)，逐次结果见 [原始实验 JSON](benchmark_results.json)。", "",
        "## 实验一  最短路交叉验证", "",
        "| 站点 | 分层节点 | Dijkstra (ms) | Floyd (ms) | 最大绝对误差 |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in data["exp1_complexity"]:
        lines.append(f"| {row['n']} | {row['expanded']} | {row['dijkstra_ms']:.2f} | {row['floyd_ms']:.2f} | {row['max_error']:.2e} |")
    lines += ["", "可达性逐对一致。耗时来自单机运行，规模结论应结合复杂度分析。 [复杂度图](exp1_complexity.svg)", "",
              "## 实验二  微型精确校验与限时受限搜索", "",
              f"N=4，至多两条无重复站点的开链。B&B 与独立穷举均得 **{exact['oracle_obj']:.4f}**，穷举中有 {exact['oracle_feasible_networks']} 种可行线路编码。", "",
              "N=6–9 使用候选裁剪和 2.5 秒预算。B&B 表中的目标值为搜索所得最好记录。ACO 和 Memetic 的可用拓扑与受限 B&B 有差异。", "",
              "| 站点 | B&B 最好值 | 超时 | 展开节点 | 剪枝计数 | ACO | IM-SA-MA |",
              "| ---: | ---: | --- | ---: | ---: | ---: | ---: |"]
    for row in data["exp2_bnb"]["restricted"]:
        timeout = "是" if row["bnb_timeout"] else "否"
        lines.append(f"| {row['n']} | {row['bnb_obj']:.2f} | {timeout} | {row['bnb_nodes']} | {row['bnb_pruned']} | {row['aco_obj']:.2f} | {row['memetic_obj']:.2f} |")
    lines += ["", "## 实验三  双城比较", "",
              "- **评分**。每个起终点对选一条最快地铁路径，若地面交通同样快或更快，则走地面。需求覆盖率是选择地铁的人次占比。分配客流后再计算拥堵罚分。J(G) 等于按人次加权的平均通勤时间加上拥堵、锐角和超限罚分，越低越好。",
              "- **约束**。跨江区段按不同站点对计数，共用区段只计一次。每城都用同一个参考站测关站后的通勤增幅，这个增幅单独列出。",
              "- **比较条件**。MST 基线在最小生成树上抽取有限条线路，可能遗漏部分站点。纯 GA 和 IM-SA-MA 都从 MST、需求贪心和 ACO 方案出发，纯 GA 先断开初始环线。两者的评价次数均不含前置 ACO 搜索，计算量也不同。", ""]
    for city_key, rows in data["exp3_cities"].items():
        statistics = data["exp3_repeated"][city_key]
        lines += [f"### {statistics['case']}", "",
                  f"离线样例种子 {statistics['settings']['seed']}，演化 {statistics['settings']['generations']} 代，关闭参考站「{statistics['failure_station']}」。",
                  "", "| 方法 | J(G) | 通勤 (min) | 需求覆盖率 | 造价 | 跨江区段 | 关站后增幅 | 评价次数 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for row in rows:
            lines.append(f"| {row['alg']} | {row['obj']:.2f} | {row['commute_min']:.2f} | {row['served_pct']:.1f}% | {row['cost']:.1f} | {row['tunnels']} | {row['hub_fail_pct']:+.1f}% | {row['evaluations']} |")
        best = min(rows, key=lambda row: row["obj"])
        lines += ["", f"该样例中 **{best['alg']}** 的 J(G) 最低。 [线网对比 SVG](exp3_{city_key}_comparison.svg)", "",
                  "种子 " + "、".join(statistics["trials"]) + " 的重复运行统计如下。",
                  "", "| 方法 | J(G) 均值 | J(G) 样本标准差 | 覆盖率均值 (%) | 关站增幅均值 (%) |",
                  "| --- | ---: | ---: | ---: | ---: |"]
        for row in rows:
            stat = statistics["summary"][row["id"]]
            sd = stat["obj"]["sd"]
            spread = "—" if sd is None else f"{sd:.2f}"
            lines.append(f"| {row['alg']} | {stat['obj']['mean']:.2f} | {spread} | {stat['served_pct']['mean']:.1f} | {stat['hub_fail_pct']['mean']:.1f} |")
        lines.append("")
    ablation = data["exp4_ablation"]
    ablation_seeds = "、".join(str(s) for s in ablation["seeds"])
    lines += ["## 实验四  分步消融", "",
              f"杭州，种子 {ablation_seeds}，{ablation['generations']} 代。四组固定关闭抗毁重排，后两组只改变免疫抑制。",
              "", "| 变体 | J(G) 均值 | J(G) 样本标准差 | 通勤均值 (min) | 拥堵罚分均值 | 末代多样性 | 全程平均多样性 |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for row in ablation["summary"]:
        sd = row["obj_sd"]
        spread = "—" if sd is None else f"{sd:.2f}"
        lines.append(
            f"| {row['variant']} | {row['obj_mean']:.2f} | {spread} | {row['commute_mean']:.2f} | "
            f"{row['congestion_mean']:.2f} | {row['final_diversity_mean']:.3f} | {row['mean_diversity_mean']:.3f} |"
        )
    lines += ["", "[消融与多样性图](exp4_ablation.svg)", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 7, 19, 73, 101])
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    args = parser.parse_args()
    seeds = list(dict.fromkeys(args.seeds))
    args.out.mkdir(parents=True, exist_ok=True)
    dataset = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    print("EXP 1: shortest paths", flush=True)
    complexity = run_exp1_complexity(args.out)
    print("EXP 2: branch and bound", flush=True)
    search = run_exp2_search()
    print("EXP 3: two-city comparisons", flush=True)
    city_rows, repeated = run_exp3_cities(dataset, seeds, args.out)
    print("EXP 4: ablation", flush=True)
    ablation = run_exp4_ablation(args.out, StudyConfig(**standard_cases(dataset)["hangzhou"]["config"]), seeds)
    results = {
        "python": platform.python_version(), "seeds": seeds,
        "exp1_complexity": complexity, "exp2_bnb": search, "exp3_cities": city_rows,
        "exp3_repeated": repeated, "exp4_ablation": ablation,
    }
    write_file(args.out / "benchmark_results.json", json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    write_file(args.report, render_report(results))
    print(f"Saved {args.out / 'benchmark_results.json'} and {args.report}")


if __name__ == "__main__":
    main()
