"""고장 규칙과 기존 정상 실험을 화면 없이 검증한다."""
import unittest

import controller
import faults
from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, observation, transfer_carrier, update_simulation


def setup(schedule=None, policy="nearest", *, allow_rail_faults=False):
    data = read_scenario(SCENARIO_DIR / "pizza_eight_lanes.json")
    data["설비선택"] = policy
    if schedule is not None:
        data["고장일정"] = schedule
    return create_from_data(data, allow_rail_faults=allow_rail_faults)


def advance(state, ticks=1):
    for _ in range(ticks):
        update_simulation(state, MOVE_INTERVAL)


class FaultTests(unittest.TestCase):
    def test_central_crossovers_and_auto_repair(self):
        data = read_scenario(SCENARIO_DIR / "pizza_crossovers.json")
        data.update(read_scenario(SCENARIO_DIR / "fault_schedule_basic.json"))
        for policy in ("nearest", "ect"):
            s = create_from_data(data | {"설비선택": policy})
            for row in s["lines"]:
                self.assertIn((9, row + 1), s["connections"][(9, row)])
                self.assertIn((10, row), s["connections"][(10, row + 1)])
            for tick in range(1, 1001):
                before = [c["position"] for c in s["carriers"]]
                advance(s)
                after = [c["position"] for c in s["carriers"]]
                occupied = [cell for cell in after if cell in s["connections"]]
                self.assertEqual(len(occupied), len(set(occupied)))
                for a, b in zip(before, after):
                    if a != b and a in s["connections"] and b in s["connections"]:
                        self.assertIn(b, s["connections"][a])
                        self.assertNotIn(b, s["faults"])
                        self.assertNotIn((b, a), zip(before, after))
                self.assertEqual(set(s["faults"]), {(5, 11)} if 36 <= tick < 66 else set())
                if tick == 36:
                    # 중단된 4번 캐리어가 정상 접속점으로 복귀합니다.
                    self.assertEqual(before[3], (5, 11))
                    self.assertEqual(after[3], (5, 12))
                    self.assertEqual(s["carriers"][3]["stage"], 1)
                if s["finished"]:
                    break
            self.assertEqual(s["shipped"], 8)
            self.assertEqual([e["틱"] for e in s["fault_log"]], [36, 66])

    def test_repeated_fault_schedule(self):
        data = read_scenario(SCENARIO_DIR / "pizza_crossovers.json")
        schedule = read_scenario(SCENARIO_DIR / "fault_schedule.json")["고장일정"]
        expected = [(event["발생틱"], *event["위치"]) for event in schedule]
        self.assertEqual(expected, [(36, 5, 11), (81, 14, 14), (90, 7, 9),
                                    (180, 5, 11), (202, 14, 5), (242, 5, 15)])
        for policy in ("nearest", "ect"):
            s = create_from_data(data | {"설비선택": policy, "고장일정": schedule})
            peak = 0
            deliveries = []
            for _ in range(1000):
                before = [c["position"] for c in s["carriers"]]
                completed = {c["id"] for c in s["carriers"] if c["work_done"]}
                advance(s)
                peak = max(peak, len(s["faults"]))
                occupied = set()
                for pos, c in zip(before, s["carriers"]):
                    if c["id"] in completed and c["stage"] == 0:
                        deliveries.append((c["id"], s["ticks"]))
                    now = c["position"]
                    if pos != now:
                        self.assertNotIn(now, s["faults"])
                    if now in s["connections"]:
                        self.assertNotIn(now, occupied)
                        occupied.add(now)
                if s["finished"]:
                    break
            self.assertEqual(peak, 2)
            self.assertNotIn("레일", [event["대상"] for event in s["fault_log"]])
            self.assertEqual(s["shipped"], 8)
            self.assertEqual(deliveries[5], (3, 181 if policy == "nearest" else 176))
            self.assertEqual(deliveries[-1], (2, 283))
            self.assertFalse(s["faults"])
            for kind, delay in [("고장", 0), ("복구", 30)]:
                actual = [(e["틱"] - delay, e["열"], e["행"])
                          for e in s["fault_log"] if e["사건"] == kind]
                self.assertEqual(actual, expected)

    def test_only_production_machines_can_fail(self):
        s = setup()
        for pos in [(11, 3), (14, 8), (3, 10), (0, 6), (0, 0)]:
            self.assertFalse(faults.request_manual(s, pos, True))
            self.assertFalse(faults.request_manual(s, pos, False))
            with self.assertRaisesRegex(ValueError, "생산 설비"):
                setup([{"위치": list(pos), "발생틱": 1}])
        self.assertFalse(s["_events"])
        self.assertTrue(faults.request_manual(s, (14, 9), True))
        advance(s)
        self.assertEqual(set(s["faults"]), {(14, 9)})

    def test_manual_repair_timer(self):
        s = setup()
        first, second = (14, 9), (5, 11)
        faults.request_manual(s, first, True)
        faults.request_manual(s, second, True)
        advance(s, 5)
        faults.request_manual(s, first, False)
        advance(s)
        faults.request_manual(s, first, True)
        advance(s, 24)
        self.assertEqual(set(s["faults"]), {first, second})
        advance(s)
        self.assertEqual(set(s["faults"]), {first})
        advance(s, 5)
        self.assertIn(first, s["faults"])
        advance(s)
        self.assertFalse(s["faults"])
        self.assertEqual([e["틱"] for e in s["fault_log"]], [1, 1, 6, 7, 31, 37])

    def test_normal_and_scheduled_runs(self):
        # 이전 실험의 명시적 복구 시각도 재현할 수 있어야 한다.
        schedule = [
            {"위치": [14, 9], "발생틱": 36, "복구틱": 86, "예상복구범위": [40, 60]},
            {"위치": [9, 7], "발생틱": 46, "복구틱": 106, "예상복구범위": [50, 80]},
        ]
        for policy in ("nearest", "ect"):
            normal = setup([], policy)
            advance(normal, 282)
            self.assertEqual(normal["shipped"], 8)
            s = setup(schedule, policy, allow_rail_faults=True)
            self.assertNotIn("_events", observation(s))
            self.assertFalse(faults.request_manual(s, (14, 9), True))
            while not s["finished"] and s["ticks"] < 1000:
                before = [c["position"] for c in s["carriers"]]
                advance(s)
                positions = set()
                for old, c in zip(before, s["carriers"]):
                    pos = c["position"]
                    if pos != old:
                        self.assertNotIn(pos, s["faults"])
                    if pos in s["connections"]:
                        self.assertNotIn(pos, positions)
                        positions.add(pos)
                        if old in s["connections"] and old != pos:
                            self.assertIn(pos, s["connections"][old])
                if s["ticks"] == 36:
                    self.assertEqual(s["faults"][(14, 9)], {"start": 36, "estimate": (40, 60)})
                    self.assertEqual(s["carriers"][0]["stage"], 1)
                    self.assertEqual(s["carriers"][0]["position"], (14, 8))
            self.assertEqual(s["started"], 8)
            self.assertEqual(s["shipped"], 8)
            self.assertEqual([e["틱"] for e in s["fault_log"]], [36, 46, 86, 106])
            self.assertFalse(s["faults"])

    def test_exit_only(self):
        s = setup(allow_rail_faults=True)
        advance(s, 12)
        self.assertEqual(s["carriers"][0]["position"], (6, 3))
        faults.request_manual(s, (6, 3), True)
        advance(s)
        self.assertEqual(s["carriers"][0]["position"], (7, 3))
        self.assertEqual(s["carriers"][1]["position"], (5, 3))
        faults.request_manual(s, (6, 3), False)
        advance(s)
        self.assertEqual(s["carriers"][1]["position"], (6, 3))

    def test_completion_before_failure_and_blocked_return(self):
        s = setup(allow_rail_faults=True)
        advance(s, 50)
        m = s["machine_at"][(14, 8)]
        self.assertEqual(m["remaining"], 1)
        faults.request_manual(s, (14, 9), True)
        faults.request_manual(s, (14, 8), True)
        advance(s, 2)
        self.assertEqual(s["carriers"][0]["stage"], 2)
        self.assertEqual(m["carrier_id"], 1)
        faults.request_manual(s, (14, 8), False)
        advance(s)
        self.assertEqual(s["carriers"][0]["position"], (14, 8))
        self.assertIsNone(m["carrier_id"])

    def test_access_failure_does_not_interrupt_work(self):
        s = setup(allow_rail_faults=True)
        advance(s, 35)
        faults.request_manual(s, (14, 8), True)
        advance(s, 16)
        self.assertEqual(s["carriers"][0]["stage"], 2)
        self.assertEqual(s["carriers"][0]["position"], (14, 9))

    def test_restart_when_no_other_machine(self):
        s = setup()
        advance(s, 35)
        for m in s["machines"]:
            if m["step"] == "소스":
                faults.request_manual(s, m["position"], True)
        advance(s, 8)
        target = s["machine_at"][(14, 8)]
        self.assertEqual(target["carrier_id"], 1)
        self.assertEqual(target["remaining"], 20)
        faults.request_manual(s, (14, 9), False)
        advance(s, 20)
        self.assertEqual(target["remaining"], 1)
        self.assertEqual(s["carriers"][0]["stage"], 1)
        advance(s)
        self.assertEqual(s["carriers"][0]["stage"], 2)

    def test_buffer_and_destination_restrictions(self):
        s = setup(allow_rail_faults=True)
        for pos in ((3, 10), (0, 6), (0, 0)):
            self.assertFalse(faults.request_manual(s, pos, True))
        faults.request_manual(s, (2, 10), True)
        faults.request_manual(s, (5, 2), True)
        advance(s)
        self.assertFalse(transfer_carrier(s, s["buffers"][0], 1))
        faults.request_manual(s, (2, 10), False)
        advance(s)
        self.assertNotEqual(s["carriers"][0]["dough_access"], (5, 3))

    def test_replan_on_broken_branch(self):
        s = setup(allow_rail_faults=True)
        c = {"position": (17, 8), "stage": 1, "work_done": False, "dough_access": (5, 3)}
        self.assertEqual(controller.next_rail_cell(observation(s), c), (16, 8))
        faults.request_manual(s, (16, 8), True)
        advance(s)
        self.assertEqual(controller.next_rail_cell(observation(s), c), (17, 9))

    def test_bad_schedule(self):
        item = {"위치": [14, 9], "발생틱": 10, "복구틱": 30, "예상복구범위": [10, 25]}
        for schedule in [[item, item], [item | {"복구틱": 50}], [item | {"위치": [3, 10]}]]:
            with self.assertRaises(ValueError):
                setup(schedule)


if __name__ == "__main__":
    unittest.main()
