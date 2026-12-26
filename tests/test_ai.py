"""AI가 고장 일정을 보지 않고 ECT와 비슷하게 설비를 고르는지 검증한다. numpy가 없으면 건너뛴다."""
import unittest

try:
    import numpy as np
except ImportError:
    np = None

from config import MOVE_INTERVAL
from experiment_random import random_faults, run_trial
from scenario import read_scenario
from simulation import create_from_data, update_simulation


@unittest.skipIf(np is None, "numpy가 필요합니다.")
class AiPolicyTests(unittest.TestCase):
    def test_finishes_and_stays_close_to_ect(self):
        ticks = {}
        for policy in ("ect", "ai"):
            states = [run_trial(policy, random_faults(seed, 12, 30)) for seed in range(6000, 6005)]
            self.assertTrue(all(s["finished"] and s["shipped"] == 30 for s in states))
            ticks[policy] = sum(s["ticks"] for s in states)
        self.assertLess(abs(ticks["ai"] - ticks["ect"]) / ticks["ect"], 0.05)

    def test_future_faults_do_not_change_choices(self):
        schedule = random_faults(6000, 12, 30)
        base = read_scenario("pizza_double.json") | {"목표수량": 30, "설비선택": "ai"}
        broken = create_from_data(base | {"고장일정": schedule})
        normal = create_from_data(base | {"고장일정": []})
        for _ in range(schedule[0]["발생틱"] - 1):
            update_simulation(broken, MOVE_INTERVAL)
            update_simulation(normal, MOVE_INTERVAL)
            self.assertEqual(broken["carriers"], normal["carriers"])

    def test_training_gradient(self):
        # 정답 설비의 점수를 올리는 방향으로 고치면 단순한 규칙은 금방 배워야 한다.
        import ai_policy
        import train_ai
        rng = np.random.default_rng(0)
        x = rng.random((2000, train_ai.MACHINES, len(ai_policy.FEATURES)))
        data = x, np.ones(x.shape[:2], bool), x[..., 0].argmin(1)
        model = train_ai.train(train_ai.new_model(rng), data, rng, 15)
        self.assertGreater(train_ai.agreement(model, data), 0.9)

    def test_training_does_not_peek_at_real_future(self):
        import random
        import improve_ai
        schedule = random_faults(6000, 12, 30)
        state = create_from_data(read_scenario("pizza_double.json")
                                 | {"목표수량": 30, "설비선택": "ect", "고장일정": schedule})
        for _ in range(150):
            update_simulation(state, MOVE_INTERVAL)
        positions = [c["position"] for c in state["carriers"]]
        real = {tick: dict(events) for tick, events in state["_events"].items()}
        trial = improve_ai.copy_state(state)
        self.assertEqual(trial["_events"], {})
        improve_ai.draw_future(trial, random.Random(0), 12 / 360, 360)
        self.assertNotEqual(trial["_events"], real)
        improve_ai.cost(trial)
        self.assertTrue(trial["finished"])
        # 시험 삼아 끝까지 돌려도 원래 공장은 그대로여야 한다.
        self.assertEqual((state["ticks"], state["_events"]), (150, real))
        self.assertEqual([c["position"] for c in state["carriers"]], positions)


if __name__ == "__main__":
    unittest.main()
