import math
from itertools import combinations, pairwise
from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))

from core.city_model import (
    City, Station, create_hangzhou_lite_city, create_mini_exact_city, create_shanghai_city, _segments_intersect,
)
from core.evaluator import MetroEvaluator, MetroLine, MetroNetwork
from experiments.run_benchmarks import exhaustive_open_lines
from lab import three_station_examples
from solvers.aco_metro import run_aco_metro
from solvers.branch_bound import solve_branch_and_bound
from solvers.memetic_metro import _line_crossover, run_memetic_metro


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.city = City("Three stations", [
            Station(0, "A", 0.0, 0.0, "circle", 1, 1, 0),
            Station(1, "B", 2.6, 0.0, "circle", 1, 1, 0),
            Station(2, "C", 5.2, 0.0, "circle", 1, 1, 1),
        ], [], budget_max=12, max_tunnels=1)
        self.ev = MetroEvaluator(self.city)

    def test_transfer_and_disconnected_paths(self):
        for lines, expected in [
            ([MetroLine(0, [0, 1, 2])], 7.7),
            ([MetroLine(0, [0, 1]), MetroLine(1, [1, 2])], 12.2),
            ([MetroLine(0, [0, 1])], 1e18),
        ]:
            network = MetroNetwork(lines)
            dijkstra = self.ev.sparse_dijkstra_all_pairs(network)
            floyd = self.ev.floyd_all_pairs(network)
            self.assertAlmostEqual(dijkstra[0][2], expected)
            self.assertTrue(all(math.isclose(d, f) for row_d, row_f in zip(dijkstra, floyd)
                                for d, f in zip(row_d, row_f)))

    def test_shared_tunnel_and_loop_cost(self):
        network = MetroNetwork([MetroLine(0, [0, 1, 2], True), MetroLine(1, [2, 1])])
        cost, tunnels = self.ev.construction(network)
        build = self.city.build_cost
        self.assertAlmostEqual(cost, build[0][1] + build[1][2] * 1.65 + build[2][0])
        self.assertEqual(tunnels, 2)
        self.assertFalse(self.ev.within_limits(cost, tunnels))
        self.assertTrue(self.ev.within_limits(12.0, 1))
        self.assertFalse(self.ev.within_limits(12.001, 1))

    def test_common_station_closure(self):
        network = MetroNetwork([MetroLine(0, [0, 1, 2])])
        result = self.ev.evaluate(network, failure_station=1)
        self.assertGreater(result.resilience_degradation, 0)

    def test_teaching_cases_include_demand_weighting_and_road_fallback(self):
        examples = three_station_examples()
        direct, transfer, off = (examples[key] for key in ("direct", "transfer", "off"))
        self.assertAlmostEqual(direct["commute"], 6.9)
        self.assertAlmostEqual(transfer["commute"], 9.15)
        self.assertEqual(transfer["transfers"], 1000)
        load = 1500 / 1600
        congestion = 2 * (1.8 * (load - .85) ** 2 + .15 * load ** 4)
        self.assertAlmostEqual(transfer["objective"], 9.15 + congestion)
        self.assertAlmostEqual(direct["objective"], 6.9 + congestion)
        self.assertEqual([trip["rail"] for trip in off["trips"]], [True, False, False])
        self.assertAlmostEqual(off["objective"], (6.1 + 2.6 / .6 + 15 + 2 * (5.2 / .6 + 15)) / 4)

    def test_hangzhou_reference_geography(self):
        city = create_hangzhou_lite_city()
        stops = {station.name: station for station in city.stations}
        lake = city.geography["lake"]
        lx, ly = lake["label"]
        self.assertEqual(len(stops), 28)
        self.assertEqual(lake["name"], "西湖")
        self.assertGreater(len(lake["polygons"][0][0]), 20)
        self.assertLess(stops["西溪"].x, lx)
        self.assertLess(lx, stops["龙翔桥"].x)
        self.assertLess(ly, stops["武林广场"].y)
        self.assertLess(stops["武林广场"].x, stops["杭州东站"].x)
        self.assertLess(stops["下沙金沙"].x, stops["下沙高教"].x)
        self.assertTrue(city.crosses_river[stops["钱江新城"].id][stops["奥体中心"].id])


    def test_shanghai_map_and_crossing_costs(self):
        city = create_shanghai_city()
        stops = {s.name: s for s in city.stations}
        self.assertEqual(len(stops), 28)
        self.assertEqual(sum(st.side for st in city.stations), 11)
        self.assertEqual(city.geography["river_name"], "黄浦江")
        self.assertNotIn("lake", city.geography)
        self.assertAlmostEqual(sum(map(sum, city.od)), 10000)
        self.assertLess(stops["虹桥火车站"].x, stops["人民广场"].x)
        self.assertLess(stops["人民广场"].x, stops["陆家嘴"].x)
        self.assertGreater(stops["五角场"].y, stops["徐家汇"].y)
        west, east = stops["南京东路"].id, stops["陆家嘴"].id
        self.assertTrue(city.crosses_river[west][east])
        self.assertAlmostEqual(city.build_cost[west][east], city.dist[west][east] * 2.2)
        self.assertFalse(city.crosses_river[west][stops["人民广场"].id])
        for a, b in combinations(city.stations, 2):
            hits = sum(_segments_intersect((a.x, a.y), (b.x, b.y), p, q)
                       for p, q in pairwise(city.river_polyline))
            self.assertEqual(hits % 2, a.side ^ b.side)
            self.assertEqual(city.crosses_river[a.id][b.id], hits > 0)


class SolverTests(unittest.TestCase):
    def test_branch_bound_keeps_empty_network_if_starting_line_is_worse(self):
        city = create_mini_exact_city(4, seed=14)
        evaluator = MetroEvaluator(city, edge_capacity=1)
        start = MetroNetwork([MetroLine(0, [0, 1])])
        city.budget_max = evaluator.construction(start)[0] + 1
        city.max_tunnels = 1
        empty = MetroNetwork([])
        self.assertGreater(evaluator.evaluate(start).objective, evaluator.evaluate(empty).objective)
        result = solve_branch_and_bound(city, evaluator, start, time_limit_sec=0, complete=True)
        self.assertEqual(result.best_net, empty)
        self.assertEqual(solve_branch_and_bound(city, evaluator, start, max_lines=0).best_net, empty)

    def test_every_aco_candidate_survives_final_geometry_check(self):
        class CheckingEvaluator(MetroEvaluator):
            def evaluate(self, net, compute_resilience=False, failure_station=None):
                result = super().evaluate(net, compute_resilience, failure_station)
                if not self.within_limits(result.total_cost, result.num_tunnels):
                    raise AssertionError("Ant submitted an over-limit candidate")
                return result

        city = create_hangzhou_lite_city()
        run_aco_metro(city, CheckingEvaluator(city), iterations=40, num_ants=16, seed=42)

    def test_crossover_preserves_line_identity_with_uneven_parents(self):
        a = MetroNetwork([MetroLine(0, [0, 1]), MetroLine(3, [2, 3])])
        b = MetroNetwork([MetroLine(1, [1, 2])])
        child = _line_crossover(a, b, random.Random(42))
        self.assertEqual([line.line_id for line in child.lines], [0, 1, 3])

    def test_last_generation_minimum_and_outage_measurement(self):
        old = MetroNetwork([MetroLine(0, [0, 1])])
        new = MetroNetwork([MetroLine(0, [1, 2])])
        classes = {
            (): (100.0, 0.0),
            (0, 1): (2.0, 0.0),
            (1, 2): (1.0, 1.0),
        }

        class ToyEvaluator:
            def evaluate(self, net, compute_resilience=False):
                stations = tuple(net.lines[0].stations) if net.lines else ()
                objective, failure = classes[stations]
                return SimpleNamespace(
                    objective=objective, resilience_degradation=failure if compute_resilience else 0.0,
                    avg_commute_min=objective, total_cost=1.0, num_tunnels=0,
                )

            @staticmethod
            def within_limits(cost, tunnels):
                return True

        with patch("solvers.memetic_metro.mutate_metro_topology", side_effect=lambda _, net, *a, **kw: net.copy()):
            with patch("solvers.memetic_metro._line_crossover", side_effect=[old.copy() for _ in range(9)] + [new]):
                result = run_memetic_metro(
                    None, ToyEvaluator(), [old], pop_size=3, generations=10, use_sa=False,
                    use_immune=False,
                )
        self.assertEqual(result.best_net, new)
        self.assertEqual(result.history[-1][1], 1.0)
        self.assertEqual(result.snapshots[-1][2].resilience_degradation, 1.0)

    def test_complete_branch_and_bound_matches_independent_enumeration(self):
        city = create_mini_exact_city(4, seed=14)
        evaluator = MetroEvaluator(city)
        result = solve_branch_and_bound(city, evaluator, MetroNetwork([]), complete=True, time_limit_sec=10)
        answer, count = exhaustive_open_lines(evaluator)
        self.assertFalse(result.timed_out)
        self.assertGreater(count, 1)
        self.assertAlmostEqual(result.best_eval.objective, answer)


class FixedCaseTests(unittest.TestCase):
    def test_identical_population_even_with_loop_seed(self):
        city = create_mini_exact_city(6, seed=7)
        net = MetroNetwork([MetroLine(0, [0, 1, 2, 3, 4], True)])
        variants = [
            run_memetic_metro(city, MetroEvaluator(city), [net], generations=0,
                              use_sa=i>=1, use_loop_op=i>=2,
                              use_immune=i>=3)
            for i in range(4)
        ]
        self.assertEqual(len({v.initial_digest for v in variants}), 1)
        self.assertTrue(net.lines[0].is_loop)
        self.assertTrue(all(v.history == variants[0].history for v in variants))

    def test_fourth_step_is_the_horizontal_result(self):
        from lab import load_page_data
        from experiments.run_benchmarks import standard_cases, stage_methods
        h = standard_cases(load_page_data())["hangzhou"]
        rows = stage_methods(h)
        self.assertIs(rows[-1], h["methods"][-1])
        self.assertEqual([m["id"] for m in rows], ["ga", "sa", "loop", "memetic"])
        self.assertTrue(rows[-1]["switches"]["immune"])
        self.assertFalse(rows[-2]["switches"]["immune"])
        off = next(c for c in load_page_data()["cases"] if c["city"]=="hangzhou"
                   and c["mechanism"]=="immune-off")
        for key in ("history","metrics","diversity","lines","evaluations"):
            self.assertEqual(rows[-2][key],off["methods"][-1][key])


if __name__ == "__main__":
    unittest.main()
