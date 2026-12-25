"""README에 기재한 출고 시간과 실제 시뮬레이션 결과를 대조한다."""
import csv
from pathlib import Path
import unittest

import controller
import experiment_ect
import experiment_faults
from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, update_simulation


class ResultTests(unittest.TestCase):
    def test_default_layout(self):
        self.assertEqual(read_scenario(), read_scenario(SCENARIO_DIR / "pizza_crossovers.json"))

    def test_all_example_layouts(self):
        for path in SCENARIO_DIR.glob("*.json"):
            if path.name.startswith("fault_schedule"):
                continue
            with self.subTest(layout=path.name):
                state = create_from_data(read_scenario(path))
                self.assertTrue(state["carriers"])

    def test_completion_times_without_crossovers(self):
        reference = Path(__file__).resolve().parents[1] / "docs" / "results" / "comparison.csv"
        data = read_scenario(experiment_ect.SCENARIO)
        with reference.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 16)
        self.assertEqual(
            {(int(r["캐리어"]), int(r["주문"])) for r in rows},
            {(n, m) for n in (2, 4, 6, 8) for m in (8, 20, 50, 100)},
        )
        for row in rows:
            count, orders = int(row["캐리어"]), int(row["주문"])
            for policy, column in (("nearest", "최단거리틱"), ("ect", "ECT틱")):
                with self.subTest(count=count, orders=orders, policy=policy):
                    state = experiment_ect.prepare(data, count, orders, policy)
                    metrics = experiment_ect.inspect_run(state, 10_000)
                    self.assertTrue(state["finished"])
                    self.assertEqual(state["shipped"], orders)
                    self.assertEqual(state["ticks"], int(row[column]))
                    self.assertEqual(metrics["방향차이"], 0)

    def test_completion_times_with_crossovers(self):
        cases = [(None, 250, 250, 0),
                 ("fault_schedule_basic.json", 273, 273, 2),
                 ("fault_schedule.json", 318, 325, 4)]
        for schedule, nearest, ect, expected_peak in cases:
            for policy, ticks in (("nearest", nearest), ("ect", ect)):
                with self.subTest(schedule=schedule, policy=policy):
                    state, peak = experiment_faults.run_trial(schedule, policy)
                    self.assertEqual(state["shipped"], 8)
                    self.assertEqual(state["ticks"], ticks)
                    self.assertEqual(peak, expected_peak)

    def test_limit_preserves_incomplete_run(self):
        state, _ = experiment_faults.run_trial(None, "nearest", limit=1)
        self.assertFalse(state["finished"])
        self.assertEqual(state["ticks"], 1)

    def test_first_route_difference_under_repeated_faults(self):
        data = read_scenario() | read_scenario(SCENARIO_DIR / "fault_schedule.json")
        states = [create_from_data(data | {"설비선택": p}) for p in ("nearest", "ect")]
        for _ in range(197):
            for state in states:
                update_simulation(state, MOVE_INTERVAL)
            self.assertEqual(states[0]["carriers"], states[1]["carriers"])

        cases = [((14, 8), 18, (18, 12)), ((12, 12), 10, (17, 13))]
        for state, (goal, remaining, position) in zip(states, cases):
            carrier = next(c for c in state["carriers"] if c["id"] == 5)
            self.assertEqual(carrier["position"], (17, 12))
            self.assertEqual(controller.choose_process_access(state, carrier, state["policy"]), goal)
            self.assertEqual(state["machine_at"][goal]["remaining"], remaining)
            update_simulation(state, MOVE_INTERVAL)
            self.assertEqual(carrier["position"], position)
            for _ in range(309 - 198):
                update_simulation(state, MOVE_INTERVAL)
            self.assertEqual(state["shipped"], 7)
