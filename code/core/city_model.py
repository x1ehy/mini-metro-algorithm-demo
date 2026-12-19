"""
Pure-Python City & Geographic Models for Mini Metro Intelligent Network Engine.
Zero third-party dependencies.
Includes:
  1. create_hangzhou_lite_city()  — 28 stations across the Qiantang River
  2. create_twin_river_city()     — 24 stations dual-core metropolis across a central river
  3. create_mini_exact_city(n)    — small instances for branch and bound
  4. create_synthetic_city(n)     — arbitrary N stations for Dijkstra vs Floyd complexity scaling
  5. create_shanghai_city()       — 28 anchors on both banks of the Huangpu
"""
from dataclasses import dataclass
from itertools import pairwise
import json
import math
from pathlib import Path
import random
from typing import List, Tuple


@dataclass
class Station:
    id: int
    name: str
    x: float
    y: float
    stype: str  # 'circle' (residential), 'triangle' (CBD/work), 'square' (campus/tech), 'star' (hub)
    pop: float  # morning outgoing demand weight
    jobs: float  # morning incoming attraction weight
    side: int  # 0 = north/west bank, 1 = south/east bank


def _ccw(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_intersect(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    p4: Tuple[float, float],
) -> bool:
    d1 = _ccw(p3[0], p3[1], p4[0], p4[1], p1[0], p1[1])
    d2 = _ccw(p3[0], p3[1], p4[0], p4[1], p2[0], p2[1])
    d3 = _ccw(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1])
    d4 = _ccw(p1[0], p1[1], p2[0], p2[1], p4[0], p4[1])
    return ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and (
        (d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)
    )


class City:
    """2D City with a winding river, stations, Gravity-Model OD demand matrix, and segment costs."""

    def __init__(
        self,
        name: str,
        stations: List[Station],
        river_polyline: List[Tuple[float, float]],
        budget_max: float = 480.0,
        max_tunnels: int = 5,
        river_cost_mult: float = 2.2,
        geography: dict | None = None,
    ):
        self.name = name
        self.stations = stations
        self.n = len(stations)
        self.river_polyline = river_polyline
        self.budget_max = budget_max
        self.max_tunnels = max_tunnels
        self.river_cost_mult = river_cost_mult
        self.geography = geography

        # Lec.6 Space-Time Tradeoff: precompute pairwise distances, river crossings & build costs
        self.dist: List[List[float]] = [[0.0] * self.n for _ in range(self.n)]
        self.crosses_river: List[List[bool]] = [[False] * self.n for _ in range(self.n)]
        self.build_cost: List[List[float]] = [[0.0] * self.n for _ in range(self.n)]
        self._precompute_geometry()

        # Precompute Gravity-Model OD commuting demand matrix (normalized to 10,000 rush-hour riders)
        self.od: List[List[float]] = [[0.0] * self.n for _ in range(self.n)]
        self.total_demand: float = 10000.0
        self._precompute_od_demand()

    def _segment_crosses_river(self, a: Station, b: Station) -> bool:
        if a.side != b.side:
            return True
        p1, p2 = (a.x, a.y), (b.x, b.y)
        for i in range(len(self.river_polyline) - 1):
            if _segments_intersect(p1, p2, self.river_polyline[i], self.river_polyline[i + 1]):
                return True
        return False

    def _precompute_geometry(self) -> None:
        for i in range(self.n):
            si = self.stations[i]
            for j in range(i + 1, self.n):
                sj = self.stations[j]
                d = math.hypot(si.x - sj.x, si.y - sj.y)
                cross = self._segment_crosses_river(si, sj)
                cost = d * (self.river_cost_mult if cross else 1.0)
                self.dist[i][j] = self.dist[j][i] = d
                self.crosses_river[i][j] = self.crosses_river[j][i] = cross
                self.build_cost[i][j] = self.build_cost[j][i] = cost

    def _precompute_od_demand(self) -> None:
        total = 0.0
        for i in range(self.n):
            si = self.stations[i]
            for j in range(self.n):
                if i == j:
                    continue
                sj = self.stations[j]
                d = max(self.dist[i][j], 8.0)
                type_mult = 1.0
                if si.stype == "circle" and sj.stype in ("triangle", "star"):
                    type_mult = 1.8
                elif si.stype == "circle" and sj.stype == "square":
                    type_mult = 1.4
                elif si.stype == "square" and sj.stype in ("triangle", "star"):
                    type_mult = 1.3
                elif sj.stype == "star":
                    type_mult = 1.5
                flow = type_mult * (si.pop * sj.jobs) / (d ** 0.75)
                self.od[i][j] = flow
                total += flow
        scale = 10000.0 / total if total > 0 else 1.0
        for i in range(self.n):
            for j in range(self.n):
                self.od[i][j] *= scale
        self.total_demand = 10000.0

    def angle_degrees(self, u: int, v: int, w: int) -> float:
        """Interior turn angle at station v between u->v and v->w (180 = straight, 0 = U-turn)."""
        su, sv, sw = self.stations[u], self.stations[v], self.stations[w]
        ax, ay = su.x - sv.x, su.y - sv.y
        bx, by = sw.x - sv.x, sw.y - sv.y
        na = math.hypot(ax, ay)
        nb = math.hypot(bx, by)
        if na < 1e-6 or nb < 1e-6:
            return 180.0
        cos_val = max(-1.0, min(1.0, (ax * bx + ay * by) / (na * nb)))
        return math.degrees(math.acos(cos_val))


def _load_geography(file_name: str):
    """Use one local scale on both axes, with north up and a map width of 100."""
    path = Path(__file__).resolve().parents[1] / "data" / file_name
    data = json.loads(path.read_text(encoding="utf-8"))
    anchors = {point["name"]: (point["lon"], point["lat"]) for point in data["stations"]}
    west = min(lon for lon, _ in anchors.values()) - 0.018
    east = max(lon for lon, _ in anchors.values()) + 0.018
    south = min(lat for _, lat in anchors.values()) - 0.017
    north = max(lat for _, lat in anchors.values()) + 0.017
    longitude_scale = math.cos(math.radians((south + north) / 2))
    scale = 100 / ((east - west) * longitude_scale)

    def project(lon: float, lat: float) -> Tuple[float, float]:
        return (lon - west) * longitude_scale * scale, (lat - south) * scale

    points = {name: project(*coords) for name, coords in anchors.items()}
    river = [project(*point) for point in data["river"]]
    geography = {"extent": (100, (north - south) * scale)}
    if "lake" in data:
        lake = data["lake"]
        geography["lake"] = {
            "name": lake["name"],
            "label": project(*lake["position"]),
            "polygons": [
                [[project(*point) for point in ring] for ring in polygon]
                for polygon in lake["polygons"]
            ],
        }
    return points, river, geography


def create_hangzhou_lite_city() -> City:
    """Place the 28 simulated demand nodes at their WGS84 reference stations."""
    points, river, geography = _load_geography("hangzhou.json")
    raw = [
        ("紫金港", "square", 8.5, 6.5, 0),
        ("三墩", "circle", 9.0, 2.5, 0),
        ("未来科技城", "square", 7.0, 9.0, 0),
        ("西溪", "circle", 7.5, 4.5, 0),
        ("古荡", "circle", 8.0, 5.0, 0),
        ("良渚", "circle", 8.5, 2.0, 0),
        ("武林广场", "star", 6.0, 12.0, 0),
        ("黄龙", "triangle", 5.5, 9.5, 0),
        ("西湖文化", "triangle", 7.0, 8.0, 0),
        ("拱宸桥", "circle", 8.5, 3.5, 0),
        ("凤起路", "triangle", 6.0, 10.5, 0),
        ("龙翔桥", "star", 5.5, 11.0, 0),
        ("城站", "star", 6.5, 9.0, 0),
        ("杭州东站", "star", 7.5, 11.5, 0),
        ("丁桥", "circle", 9.0, 2.5, 0),
        ("钱江新城", "triangle", 5.0, 12.0, 0),
        ("九堡", "circle", 8.0, 4.0, 0),
        ("下沙高教", "square", 9.0, 7.0, 0),
        ("下沙金沙", "circle", 7.5, 4.5, 0),
        ("之江", "circle", 8.0, 3.0, 0),
        ("滨江高新", "square", 6.5, 11.5, 1),
        ("江南大道", "triangle", 6.0, 10.0, 1),
        ("奥体中心", "star", 6.5, 10.5, 1),
        ("钱江世纪城", "triangle", 6.5, 9.5, 1),
        ("浦沿", "circle", 9.0, 3.0, 1),
        ("湘湖", "circle", 8.5, 3.5, 1),
        ("萧山市心", "triangle", 8.5, 7.5, 1),
        ("萧山科技", "square", 7.0, 6.5, 1),
    ]
    stations = [
        Station(i, name, *points[name], stype, pop, jobs, side)
        for i, (name, stype, pop, jobs, side) in enumerate(raw)
    ]
    return City(
        name="Hangzhou-Lite (钱塘江 28 站)",
        stations=stations,
        river_polyline=river,
        budget_max=480.0,
        max_tunnels=5,
        river_cost_mult=2.2,
        geography=geography,
    )


def create_shanghai_city() -> City:
    """Shanghai subset. Demand profiles are scenario assumptions, not measured traffic."""
    points, river, geography = _load_geography("shanghai.json")
    geography["river_name"] = "黄浦江"
    profiles = {
        "star": (7.0, 11.0, "虹桥火车站 上海火车站 上海南站 人民广场 世纪大道 龙阳路 东方体育中心"),
        "triangle": (5.5, 10.0, "中山公园 静安寺 南京东路 豫园 徐家汇 五角场 打浦桥 陆家嘴"),
        "square": (6.5, 10.5, "张江高科 广兰路 金桥路"),
        "circle": (9.0, 3.5, "淞虹路 上海动物园 真如 莘庄 大连路 汶水路 巨峰路 蓝天路 三林 御桥"),
    }
    weights = {name: (kind, pop, jobs) for kind, (pop, jobs, names) in profiles.items()
               for name in names.split()}
    if weights.keys() != points.keys():
        raise ValueError("Missing Shanghai anchor or demand profile")
    stations = []
    for name, (x, y) in points.items():
        # The reach spans the study area from south to north. Count hits to the west.
        side = sum((ay > y) != (by > y) and ax + (y - ay) * (bx - ax) / (by - ay) < x
                   for (ax, ay), (bx, by) in pairwise(river)) % 2
        stations.append(Station(len(stations), name, x, y, *weights[name], side))
    return City("上海黄浦江 28 站", stations, river, budget_max=480.0, max_tunnels=5,
                river_cost_mult=2.2, geography=geography)


def create_abstract_city() -> City:
    """28-station stylized Hangzhou map with Qiantang River."""
    river = [
        (0.0, 26.0),
        (16.0, 28.0),
        (32.0, 33.0),
        (48.0, 38.0),
        (64.0, 44.0),
        (80.0, 52.0),
        (100.0, 62.0),
    ]
    raw = [
        ("紫金港", 18, 82, "square", 8.5, 6.5, 0),
        ("三墩", 10, 88, "circle", 9.0, 2.5, 0),
        ("未来科技城", 8, 66, "square", 7.0, 9.0, 0),
        ("西溪", 22, 68, "circle", 7.5, 4.5, 0),
        ("古荡", 30, 72, "circle", 8.0, 5.0, 0),
        ("良渚", 28, 92, "circle", 8.5, 2.0, 0),
        ("武林广场", 44, 68, "star", 6.0, 12.0, 0),
        ("黄龙", 36, 60, "triangle", 5.5, 9.5, 0),
        ("西湖文化", 48, 77, "triangle", 7.0, 8.0, 0),
        ("拱宸桥", 44, 88, "circle", 8.5, 3.5, 0),
        ("凤起路", 45, 58, "triangle", 6.0, 10.5, 0),
        ("龙翔桥", 40, 50, "star", 5.5, 11.0, 0),
        ("城站", 50, 48, "star", 6.5, 9.0, 0),
        ("杭州东站", 64, 74, "star", 7.5, 11.5, 0),
        ("丁桥", 62, 90, "circle", 9.0, 2.5, 0),
        ("钱江新城", 60, 55, "triangle", 5.0, 12.0, 0),
        ("九堡", 76, 76, "circle", 8.0, 4.0, 0),
        ("下沙高教", 90, 74, "square", 9.0, 7.0, 0),
        ("下沙金沙", 82, 63, "circle", 7.5, 4.5, 0),
        ("之江", 22, 42, "circle", 8.0, 3.0, 0),
        ("滨江高新", 44, 26, "square", 6.5, 11.5, 1),
        ("江南大道", 54, 30, "triangle", 6.0, 10.0, 1),
        ("奥体中心", 66, 36, "star", 6.5, 10.5, 1),
        ("钱江世纪城", 75, 41, "triangle", 6.5, 9.5, 1),
        ("浦沿", 35, 15, "circle", 9.0, 3.0, 1),
        ("湘湖", 56, 14, "circle", 8.5, 3.5, 1),
        ("萧山市心", 74, 22, "triangle", 8.5, 7.5, 1),
        ("萧山科技", 90, 36, "square", 7.0, 6.5, 1),
    ]
    stations = [
        Station(i, name, float(x), float(y), stype, float(pop), float(jobs), side)
        for i, (name, x, y, stype, pop, jobs, side) in enumerate(raw)
    ]
    return City(
        name="Hangzhou-Lite (钱塘江 28 站)",
        stations=stations,
        river_polyline=river,
        budget_max=480.0,
        max_tunnels=5,
        river_cost_mult=2.2,
    )


def create_twin_river_city() -> City:
    """24-station Dual-Core Metropolis split horizontally by a central river."""
    river = [
        (0.0, 50.0),
        (22.0, 47.0),
        (50.0, 53.0),
        (78.0, 48.0),
        (100.0, 51.0),
    ]
    raw = [
        # North Core (residential ring + North CBD)
        ("北岭", 14, 86, "circle", 9.0, 2.5, 0),
        ("科创园", 30, 88, "square", 7.0, 8.5, 0),
        ("云溪", 50, 90, "circle", 9.5, 2.0, 0),
        ("东郊", 72, 86, "circle", 8.5, 3.0, 0),
        ("港湾", 88, 82, "circle", 8.0, 4.0, 0),
        ("西站", 12, 68, "star", 7.0, 10.0, 0),
        ("金融街", 32, 70, "triangle", 5.5, 12.0, 0),
        ("中央广场", 50, 72, "star", 6.0, 12.5, 0),
        ("商务区", 68, 70, "triangle", 6.0, 11.0, 0),
        ("高教区", 86, 66, "square", 8.5, 7.5, 0),
        ("滨河西", 26, 57, "circle", 7.5, 5.5, 0),
        ("江畔北", 62, 58, "triangle", 6.0, 9.0, 0),
        # South Core (tech hub + southern suburbs)
        ("南岸西", 20, 38, "circle", 8.5, 4.5, 1),
        ("软件谷", 38, 36, "square", 6.5, 11.5, 1),
        ("会展中心", 58, 38, "star", 6.0, 11.0, 1),
        ("新天地", 78, 36, "triangle", 6.5, 9.5, 1),
        ("空港东", 91, 32, "star", 7.0, 8.5, 1),
        ("翠湖", 12, 20, "circle", 9.0, 2.5, 1),
        ("南城", 32, 18, "circle", 8.5, 4.0, 1),
        ("大学城", 52, 20, "square", 8.5, 8.0, 1),
        ("湿地公园", 70, 18, "circle", 8.0, 3.0, 1),
        ("南站", 86, 14, "star", 7.5, 9.0, 1),
        ("花园村", 44, 10, "circle", 8.5, 2.0, 1),
        ("产业港", 66, 28, "triangle", 6.0, 8.5, 1),
    ]
    stations = [
        Station(i, name, float(x), float(y), stype, float(pop), float(jobs), side)
        for i, (name, x, y, stype, pop, jobs, side) in enumerate(raw)
    ]
    return City(
        name="Twin-River Metropolis (双核跨江 24 站)",
        stations=stations,
        river_polyline=river,
        budget_max=430.0,
        max_tunnels=4,
        river_cost_mult=2.2,
    )


def create_mini_exact_city(n: int = 8, seed: int = 7) -> City:
    """Create a small station set on two banks for branch-and-bound experiments."""
    rng = random.Random(seed)
    river = [(0.0, 48.0), (50.0, 52.0), (100.0, 48.0)]
    stypes = ["circle", "triangle", "square", "star"]
    # Place well-spaced stations on both banks
    coords: List[Tuple[float, float]] = []
    for i in range(n):
        side = 0 if i < (n + 1) // 2 else 1
        for _ in range(50):
            x = rng.uniform(12.0, 88.0)
            y = rng.uniform(58.0, 88.0) if side == 0 else rng.uniform(12.0, 42.0)
            if all(math.hypot(x - cx, y - cy) > 16.0 for cx, cy in coords):
                coords.append((x, y))
                break
        else:
            coords.append((15.0 + i * (70.0 / max(n - 1, 1)), 72.0 if side == 0 else 28.0))

    stations = []
    for i, (x, y) in enumerate(coords):
        side = 0 if y > 50.0 else 1
        st = stypes[i % len(stypes)]
        pop = rng.uniform(5.0, 9.5)
        jobs = rng.uniform(4.0, 11.0)
        stations.append(Station(i, f"S{i}", x, y, st, pop, jobs, side))

    return City(
        name=f"Mini-Exact-{n}",
        stations=stations,
        river_polyline=river,
        budget_max=170.0 + n * 16.0,
        max_tunnels=2,
        river_cost_mult=1.8,
    )


def create_synthetic_city(n: int, seed: int = 101) -> City:
    """Synthetic N-station city for Dijkstra vs Floyd asymptotic complexity scaling (Exp 1)."""
    rng = random.Random(seed)
    river = [(0.0, 50.0), (100.0, 50.0)]
    stypes = ["circle", "triangle", "square", "star"]
    stations = []
    for i in range(n):
        x = rng.uniform(5.0, 95.0)
        y = rng.uniform(5.0, 95.0)
        side = 0 if y >= 50.0 else 1
        stations.append(
            Station(i, f"N{i}", x, y, stypes[i % 4], rng.uniform(4.0, 9.0), rng.uniform(4.0, 10.0), side)
        )
    return City(
        name=f"Synthetic-{n}",
        stations=stations,
        river_polyline=river,
        budget_max=n * 18.0,
        max_tunnels=max(4, n // 6),
        river_cost_mult=2.0,
    )
