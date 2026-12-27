"""캐리어와 생산 설비를 두 배로 늘린 배치와 설비 앞 반대 방향 이동을 검증한다."""
from collections import Counter
import random
import unittest

import experiment_random
from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, update_simulation


def setup(policy="nearest", schedule=(), **changes):
    data = read_scenario("pizza_double.json")
    return create_from_data(data | {"설비선택": policy, "고장일정": list(schedule)} | changes)


def random_faults(seed, count, last_tick):
    rng = random.Random(seed)
    machines = sorted(tuple(m["위치"]) for m in read_scenario("pizza_double.json")["생산설비"])
    return [{"위치": list(pos), "발생틱": rng.randint(10, last_tick)}
            for pos in rng.sample(machines, count)]


class DoubleLayoutTests(unittest.TestCase):
    def run_checked(self, state, limit):
        """한 틱씩 진행하며 충돌, 마주 보기, 연결되지 않은 이동이 없는지 확인한다."""
        rails = state["connections"]
        while not state["finished"] and state["ticks"] < limit:
            before = [c["position"] for c in state["carriers"]]
            update_simulation(state, MOVE_INTERVAL)
            after = [c["position"] for c in state["carriers"]]
            occupied = [cell for cell in after if cell in rails]
            self.assertEqual(len(occupied), len(set(occupied)))
            inside = [m["carrier_id"] for m in state["machines"] if m["carrier_id"] is not None]
            self.assertEqual(len(inside), len(set(inside)))
            moves = {(a, b) for a, b in zip(before, after) if a != b and a in rails and b in rails}
            for a, b in moves:
                self.assertIn(b, rails[a])
                self.assertNotIn((b, a), moves)
        self.assertTrue(state["finished"], f"{state['ticks']}틱까지 {state['shipped']}판 출고")

    def test_twice_as_many_carriers_and_machines(self):
        base, double = create_from_data(read_scenario()), setup()
        self.assertEqual(len(double["carriers"]), 2 * len(base["carriers"]))
        steps = [Counter(m["step"] for m in s["machines"]) for s in (base, double)]
        self.assertEqual(steps[1], {step: 2 * n for step, n in steps[0].items()})

    def test_every_machine_has_a_turn(self):
        state = setup()
        without = setup(설비반대이동=False)
        for machine in state["machines"]:
            x, y = machine["access"]
            opposite = (x, y + 1) if y in state["lines"] else (x, y - 1)
            self.assertIn(opposite, state["connections"][(x, y)])
            self.assertNotIn((x, y), state["connections"][opposite])
            self.assertNotIn(opposite, without["connections"][(x, y)])

    def test_completion_times(self):
        for policy, ticks in (("nearest", 269), ("ect", 227)):
            with self.subTest(policy=policy):
                state = setup(policy)
                self.run_checked(state, 1000)
                self.assertEqual((state["shipped"], state["ticks"]), (16, ticks))

    def test_no_gridlock_under_random_faults(self):
        for policy in ("nearest", "ect"):
            for seed in range(8):
                with self.subTest(policy=policy, seed=seed):
                    self.run_checked(setup(policy, random_faults(seed, 12, 300), 목표수량=30), 3000)

    def test_sixteen_carriers(self):
        # 보관소를 가득 채워 캐리어 16대로 돌려도 이동 계획이 매 틱 끝나야 한다.
        buffers = [b | {"초기대수": 4} for b in read_scenario("pizza_double.json")["보관소"]]
        state = setup("nearest", experiment_random.random_faults(300453, 12, 30), 보관소=buffers, 목표수량=30)
        self.assertEqual(len(state["carriers"]), 16)
        self.run_checked(state, 3000)

    def test_crowded_schedules(self):
        # 캐리어가 한곳에 몰려 길이 막히기 쉬운 일정이다.
        for seed, count in ((6, 12), (61, 24)):
            with self.subTest(seed=seed):
                rng = random.Random(seed)
                machines = sorted(m["position"] for m in setup()["machines"])
                schedule = [{"위치": list(pos), "발생틱": rng.randint(10, 720)}
                            for pos in rng.sample(machines, count)]
                self.run_checked(setup("nearest", schedule, 목표수량=60), 3000)

    def test_example_fault_schedule(self):
        schedule = read_scenario(SCENARIO_DIR / "fault_schedule_double.json")["고장일정"]
        for policy in ("nearest", "ect"):
            state = setup(policy, schedule)
            self.run_checked(state, 1000)
            self.assertEqual(sum(e["사건"] == "고장" for e in state["fault_log"]), len(schedule))

    def test_bad_settings(self):
        for changes in ({"설비반대이동": "예"}, {"공정간라인이동": False}):
            with self.assertRaisesRegex(ValueError, "설비반대이동"):
                setup(**changes)
        # 기존 배치에서 두 설비를 같은 열의 위아래 레일에 두면 서로 마주 본다.
        data = read_scenario("pizza_double.json")
        data["생산설비"][4].update({"위치": [6, 5], "접속점": [6, 4]})
        with self.assertRaisesRegex(ValueError, "마주"):
            create_from_data(data)


if __name__ == "__main__":
    unittest.main()
