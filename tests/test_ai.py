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
    def test_stage1_finishes_and_stays_close_to_ect(self):
        import ai_policy
        ai_policy.use_model(ai_policy.load_model(ai_policy.STAGE1_PATH))
        self.addCleanup(ai_policy.use_model, None)
        ticks = {}
        for policy in ("ect", "ai"):
            states = [run_trial(policy, random_faults(seed, 12, 30)) for seed in range(6000, 6005)]
            self.assertTrue(all(s["finished"] and s["shipped"] == 30 for s in states))
            ticks[policy] = sum(s["ticks"] for s in states)
        self.assertLess(abs(ticks["ai"] - ticks["ect"]) / ticks["ect"], 0.05)

    def test_stage2_finishes_and_is_not_slower_than_ect(self):
        ticks = {}
        for policy in ("ect", "ai"):
            states = [run_trial(policy, random_faults(seed, 12, 30)) for seed in range(6000, 6010)]
            self.assertTrue(all(s["finished"] and s["shipped"] == 30 for s in states))
            ticks[policy] = sum(s["ticks"] for s in states)
        self.assertLessEqual(ticks["ai"], ticks["ect"])

    def test_future_faults_do_not_change_choices(self):
        schedule = random_faults(6000, 12, 30)
        base = read_scenario("pizza_double.json") | {"목표수량": 30, "설비선택": "ai"}
        broken = create_from_data(base | {"고장일정": schedule})
        normal = create_from_data(base | {"고장일정": []})
        for _ in range(schedule[0]["발생틱"] - 1):
            update_simulation(broken, MOVE_INTERVAL)
            update_simulation(normal, MOVE_INTERVAL)
            self.assertEqual(broken["carriers"], normal["carriers"])

    def test_recording_choices_does_not_change_the_run(self):
        from experiment_ai import compare_choices, finish
        for seed in (6000, 6001):
            total, different, ticks = compare_choices((seed, 12, 30))
            self.assertEqual(ticks, finish(("ai", seed, 12, 30)))
            self.assertGreater(total, len(different))

    def test_equal_machines_get_equal_scores(self):
        # 조건이 같은 설비끼리는 계산 순서와 관계없이 점수가 같아야 한다.
        import ai_policy
        rng = np.random.default_rng(0)
        model = ai_policy.load_model()
        for count in range(2, 9):
            for row in rng.random((200, len(ai_policy.FEATURES))):
                points = ai_policy.scores(model, np.tile(row, (count, 1)))
                self.assertEqual(len(set(points)), 1)

    def test_training_gradient(self):
        # 정답 설비의 점수를 올리는 방향으로 고치면 단순한 규칙은 금방 배워야 한다.
        import train_ai
        rng = np.random.default_rng(0)
        x = rng.random((2000, train_ai.MACHINES, 7))
        data = x, np.ones(x.shape[:2], bool), x[..., 0].argmin(1)
        model = train_ai.train(train_ai.new_model(rng), data, rng, 15)
        self.assertGreater(train_ai.agreement(model, data), 0.9)


if __name__ == "__main__":
    unittest.main()
