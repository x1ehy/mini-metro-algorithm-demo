"""Build the offline exhibition and run fresh experiments on localhost."""

import argparse
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import platform
from tempfile import NamedTemporaryFile
from threading import Lock

from core.city_model import City, Station
from core.evaluator import MetroEvaluator, MetroLine, MetroNetwork
from core.study import CITY_FACTORIES, StudyConfig, export_study, run_study


CODE_DIR = Path(__file__).resolve().parent
DATA_PATH = CODE_DIR / "outputs" / "study_results.json"
PAGE_PATH = CODE_DIR.parent / "pre" / "index.html"
WEB_DIR = CODE_DIR / "web"
ABSTRACT_CASE_PATH = CODE_DIR / "data" / "hangzhou_abstract.json"
PRESETS = {"tight": 0.8, "standard": 1.0, "expanded": 1.2}


def serialize(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
        temporary.write(content)
    Path(temporary.name).replace(path)


def generate_data() -> None:
    base = StudyConfig()
    cases = []
    for key, factory in CITY_FACTORIES.items():
        standard_budget = factory().budget_max
        for preset, multiplier in PRESETS.items():
            budget = round(standard_budget * multiplier)
            configs = {"standard": base}
            if preset == "standard":
                configs.update({
                    "feedback-off": replace(base, feedback=False),
                    "immune-off": replace(base, immune=False),
                })
            for mechanism, config in configs.items():
                print(f"{key} | budget={budget} | {mechanism}", flush=True)
                case = export_study(key, config, *run_study(key, config, budget))
                cases.append({"preset": preset, "mechanism": mechanism, **case})
    dataset = {
        "version": 1,
        "python": platform.python_version(),
        "command": "python -B -X utf8 code/lab.py generate",
        "cases": cases,
    }
    write_file(DATA_PATH, serialize(dataset) + "\n")
    print(DATA_PATH)


def three_station_examples() -> dict:
    """Score the three teaching networks with the same evaluator as the city experiments."""
    stations = [Station(i, name, 2.6 * i, 0, "circle", 1, 1, 0) for i, name in enumerate("ABC")]
    city = City("ABC", stations, [])
    city.od = [[0, 500, 1000], [0, 0, 500], [0, 0, 0]]
    city.total_demand = sum(map(sum, city.od))
    evaluator = MetroEvaluator(city)
    examples = {}
    for mode, paths in (
        ("direct", [[0, 1, 2]]),
        ("transfer", [[0, 1], [1, 2]]),
        ("off", [[0, 1]]),
    ):
        network = MetroNetwork([MetroLine(i, path) for i, path in enumerate(paths)])
        result = evaluator.evaluate(network)
        distance = evaluator.sparse_dijkstra_all_pairs(network)
        examples[mode] = {
            "trips": [
                {"from": stations[i].name, "to": stations[j].name, "demand": city.od[i][j],
                 "minutes": min(distance[i][j], evaluator.fallback_time[i][j]),
                 "rail": distance[i][j] < evaluator.fallback_time[i][j]}
                for i, j in [(0, 1), (1, 2), (0, 2)]
            ],
            "transfers": result.station_transfers[1],
            "commute": result.avg_commute_min,
            "congestion": result.congestion_penalty,
            "objective": result.objective,
        }
    return examples


def load_page_data() -> dict:
    dataset = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    dataset["examples"] = [json.loads(ABSTRACT_CASE_PATH.read_text(encoding="utf-8"))]
    dataset["lesson"] = three_station_examples()
    return dataset


def render_page(dataset: dict) -> str:
    template = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    page = template.replace("/* INLINE_CSS */", css).replace("/* INLINE_JS */", js)
    return page.replace("{{DATASET}}", serialize(dataset).replace("<", "\\u003c"))


def build_page() -> None:
    write_file(PAGE_PATH, render_page(load_page_data()))
    print(PAGE_PATH)


class LabHandler(BaseHTTPRequestHandler):
    experiment_lock = Lock()

    def reply(self, status: int, content: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def json_reply(self, status: int, data: dict) -> None:
        self.reply(status, serialize(data).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self.reply(200, PAGE_PATH.read_bytes(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if self.path != "/api/run":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 2048 or self.headers.get_content_type() != "application/json":
                raise ValueError
            request = json.loads(self.rfile.read(length))
            city, budget, seed = request["city"], request["budget"], request["seed"]
            feedback, immune = request["feedback"], request["immune"]
            if city not in CITY_FACTORIES or type(budget) is not int or not 160 <= budget <= 750:
                raise ValueError
            if type(seed) is not int or not 0 <= seed <= 99999:
                raise ValueError
            if type(feedback) is not bool or type(immune) is not bool:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            self.json_reply(400, {"error": "请检查场景、预算（160–750）或种子（0–99999）。"})
            return

        if not self.experiment_lock.acquire(blocking=False):
            self.json_reply(409, {"error": "上一组实验还在运行，请稍后重试。"})
            return
        try:
            config = StudyConfig(
                seed=seed, ants=12, iterations=25, population=14, generations=35, sa_steps=10,
                feedback=feedback, immune=immune,
            )
            case = export_study(city, config, *run_study(city, config, budget))
            self.json_reply(200, {"preset": "live", "mechanism": "live", **case})
        finally:
            self.experiment_lock.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "build", "serve"))
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.command == "generate":
        generate_data()
    elif args.command == "build":
        build_page()
    else:
        if not PAGE_PATH.is_file():
            parser.error("Generate the data and build the offline page first.")
        with ThreadingHTTPServer(("127.0.0.1", args.port), LabHandler) as server:
            print(f"Mini Metro Lab  http://127.0.0.1:{server.server_port}/", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
