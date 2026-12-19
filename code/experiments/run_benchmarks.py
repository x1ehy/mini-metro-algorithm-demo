"""Render the fixed case directly from lab.py data. No independent resampling."""

from dataclasses import asdict
from itertools import permutations, product
import json
from pathlib import Path
import sys

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))

from core.evaluator import MetroEvaluator, MetroLine, MetroNetwork
from core.study import CASE_SEED, CITY_FACTORIES, StudyConfig
from lab import DATA_PATH, write_file, build_page
from viz.svg_renderer import render_ablation_svg, render_comparison_svg


OUT_DIR = CODE_DIR / "outputs"
REPORT_PATH = CODE_DIR.parent / "report" / "实验报告.md"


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
                          [frame["generation"] for frame in methods["memetic"]["frames"]], CASE_SEED)


def stage_methods(case):
    return [case['methods'][3], *case['steps'], case['methods'][4]]


def tables(dataset):
    standard=standard_cases(dataset)
    result={}
    for city,c in standard.items():
        lines=["| 方法 | J(G) ↓ | 通勤 / 分钟 | 需求覆盖率 | 拥堵罚分 | 造价 | 跨江段数 | 关站增幅 |",
               "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for m in c['methods']:
            v=m['metrics']
            j=f"{v['obj']:.4f}"
            if m['id']=='memetic':
                j=f"**{j}**"
            lines.append(f"| {m['name']} | {j} | {v['commute_min']:.2f} | {v['served_pct']:.2f}% | "
                         f"{v['congestion_penalty']:.2f} | {v['cost']:.2f} | {v['tunnels']} | {v['hub_fail_pct']:.2f}% |")
        result[city]="\n".join(lines)
    lines=["| 杭州阶段 | J(G) ↓ | 较上步降幅 | 通勤 / 分钟 | 末代距离 | 评价次数 | 用时 / 秒 |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for i,m in enumerate(stage_methods(standard['hangzhou'])):
        name=["纯 GA","+ 模拟退火","+ 成环算子","+ 免疫抑制（完整）"][i]
        gain="—" if not i else f"{m['gain_pct']:.2f}%"
        lines.append(f"| {i+1}. {name} | {m['metrics']['obj']:.4f} | {gain} | {m['metrics']['commute_min']:.2f} | "
                     f"{m['diversity'][-1][1]:.4f} | {m['evaluations']:,} | {m['time_sec']:.3f} |")
    result['steps']="\n".join(lines)
    return result


def render_report(text,dataset):
    for key,table in tables(dataset).items():
        start,end=f"<!-- {key} -->",f"<!-- /{key} -->"
        left,rest=text.split(start)
        _,right=rest.split(end)
        text=left+start+"\n\n"+table+"\n\n"+end+right
    return text


def main():
    dataset=json.loads(DATA_PATH.read_text(encoding="utf-8"))
    for key,case in standard_cases(dataset).items():
        assert case['config']==asdict(StudyConfig())
        render_cached_case(key,case,OUT_DIR)
        if key=='hangzhou':
            render_ablation_svg(stage_methods(case), CASE_SEED, OUT_DIR/'exp4_ablation.svg')
    write_file(REPORT_PATH,render_report(REPORT_PATH.read_text(encoding="utf-8"),dataset))
    build_page()


if __name__=="__main__":
    main()
