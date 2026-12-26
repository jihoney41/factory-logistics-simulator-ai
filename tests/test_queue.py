"""대기열 규칙이 앞서 도착할 캐리어의 작업 시간까지 계산하는지 검증한다."""
import unittest

import controller
from experiment_random import random_faults, run_trial


def small_state(heading, spot="앞"):
    """설비 두 대가 있는 작은 예시. 가까운 설비 A는 4칸, 먼 설비 B는 7칸 떨어져 있다."""
    carriers = [{"id": 1, "position": "나", "stage": 1, "work_done": False},
                {"id": 2, "position": spot, "stage": 1, "work_done": False}]
    return carriers[0], {
        "carriers": carriers, "heading": heading, "faults": {}, "stage_goals": [[], ["A", "B"]],
        "connections": {"나": ["앞", "뒤"], "앞": [], "뒤": []},
        "distances": {"A": {"나": 4, "앞": 2, "뒤": 6}, "B": {"나": 7, "앞": 9, "뒤": 9}},
        "machine_at": {goal: {"position": goal, "access": goal, "remaining": 0, "duration": 10} for goal in "AB"},
    }


class QueueRuleTests(unittest.TestCase):
    def test_counts_only_carriers_that_arrive_first(self):
        for heading, spot, ahead in (({2: "A"}, "앞", 1), ({2: "A"}, "뒤", 0), ({2: "B"}, "앞", 0), ({}, "앞", 0)):
            carrier, state = small_state(heading, spot)
            self.assertEqual(controller.carriers_ahead(state, carrier, "A"), ahead)

    def test_avoids_machine_with_carrier_ahead(self):
        # 앞차가 A로 가면 A는 10틱 더 기다려야 하므로 3칸 더 먼 B가 빠르다. ECT는 이를 모른다.
        carrier, state = small_state({2: "A"})
        self.assertEqual(controller.choose_process_access(state, carrier, "ect"), "A")
        self.assertEqual(controller.choose_process_access(state, carrier, "queue"), "B")
        carrier, state = small_state({})
        self.assertEqual(controller.choose_process_access(state, carrier, "queue"), "A")

    def test_finishes_every_order(self):
        for seed in range(6000, 6005):
            state = run_trial("queue", random_faults(seed, 12, 30))
            self.assertTrue(state["finished"])
            self.assertEqual(state["shipped"], 30)


if __name__ == "__main__":
    unittest.main()
