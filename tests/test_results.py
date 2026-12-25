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
                 ("fault_schedule_basic.json", 283, 283, 1),
                 ("fault_schedule.json", 283, 283, 2)]
        for schedule, nearest, ect, expected_peak in cases:
            for policy, ticks in (("nearest", nearest), ("ect", ect)):
                with self.subTest(schedule=schedule, policy=policy):
                    state, peak = experiment_faults.run_trial(schedule, policy)
                    self.assertEqual(state["shipped"], 8)
                    self.assertEqual(state["ticks"], ticks)
                    self.assertEqual(peak, expected_peak)
                    self.assertEqual(len(state["shipment_ticks"]), 8)
                    self.assertEqual(state["shipment_ticks"][-1], ticks)

    def test_machine_schedule_design(self):
        positions = {tuple(m["위치"]) for m in read_scenario()["생산설비"]}
        self.assertEqual(len(positions), 16)
        singles = set()
        seeds = set()
        for group, case, events in experiment_faults.comparison_cases(sweep=True):
            targets = [tuple(e["위치"]) for e in events]
            self.assertTrue(set(targets) <= positions)
            if group == "단일":
                self.assertEqual(len(targets), 1)
                singles.add((targets[0], events[0]["발생틱"]))
            elif group == "반복":
                seeds.add(case)
                self.assertEqual(len(set(targets)), 12)
                self.assertEqual([e["발생틱"] for e in events],
                                 [14, 36, 62, 81, 90, 90, 122, 144, 180, 202, 220, 242])
        self.assertEqual(singles, {(pos, t) for pos in positions
                                   for t in (20, 60, 100, 140, 180, 220)})
        self.assertEqual(seeds, {f"seed-{i}" for i in range(100)})

    def test_machine_comparison_matches_csv(self):
        reference = Path(__file__).resolve().parents[1] / "docs" / "results" / "machine_faults.csv"
        with reference.open(encoding="utf-8-sig", newline="") as f:
            recorded = list(csv.DictReader(f))
        rows = experiment_faults.compare(sweep=True)
        self.assertEqual(len(rows), 398)
        for a, b in zip(rows[::2], rows[1::2]):
            self.assertEqual((a["정책"], b["정책"]), ("nearest", "ect"))
            for key in ("구분", "조건", "고장일정"):
                self.assertEqual(a[key], b[key])
        for actual, expected in zip(rows, recorded, strict=True):
            self.assertEqual(actual["발생건수"], len(actual["고장일정"].split()))
            self.assertEqual({k: str(v) for k, v in actual.items()}, expected)

    def test_limit_preserves_incomplete_run(self):
        state, _ = experiment_faults.run_trial(None, "nearest", limit=1)
        self.assertFalse(state["finished"])
        self.assertEqual(state["ticks"], 1)
        rows = experiment_faults.compare(limit=1)
        self.assertTrue(all(r["완료틱"] is None and r["출고수"] == 0 for r in rows))

    def test_first_route_difference_under_repeated_faults(self):
        data = read_scenario() | read_scenario(SCENARIO_DIR / "fault_schedule.json")
        states = [create_from_data(data | {"설비선택": p}) for p in ("nearest", "ect")]
        for _ in range(69):
            for state in states:
                update_simulation(state, MOVE_INTERVAL)
            self.assertEqual(states[0]["carriers"], states[1]["carriers"])

        cases = [((7, 8), 3, 15, (9, 8)), ((14, 8), 12, 5, (10, 7))]
        for state, (goal, distance, remaining, position) in zip(states, cases):
            carrier = next(c for c in state["carriers"] if c["id"] == 3)
            self.assertEqual(carrier["position"], (9, 7))
            self.assertEqual(controller.choose_process_access(state, carrier, state["policy"]), goal)
            self.assertEqual(state["distances"][goal][carrier["position"]], distance)
            self.assertEqual(state["machine_at"][goal]["remaining"], remaining)
            update_simulation(state, MOVE_INTERVAL)
            self.assertEqual(carrier["position"], position)
        for policy, sixth in (("nearest", 181), ("ect", 176)):
            state, _ = experiment_faults.run_trial("fault_schedule.json", policy)
            self.assertEqual(state["shipment_ticks"], [126, 143, 149, 156, 168, sixth, 250, 283])
