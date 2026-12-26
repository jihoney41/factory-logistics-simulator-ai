"""2단계 훈련이 완료 시간을 기준으로 가중치를 고르고, 훈련용과 시험용 일정을 섞지 않는지 검증한다."""
import unittest

try:
    import numpy as np
except ImportError:
    np = None


class SameProcess:
    """테스트에서는 보조 프로세스를 띄우지 않고 차례로 계산한다."""
    @staticmethod
    def map(function, jobs, chunksize=1):
        return [function(job) for job in jobs]


@unittest.skipIf(np is None, "numpy가 필요합니다.")
class ImproveAiTests(unittest.TestCase):
    def setUp(self):
        import ai_policy
        import improve_ai
        self.policy, self.improve = ai_policy, improve_ai
        self.addCleanup(ai_policy.use_model, None)

    def test_flatten_and_rebuild_keep_weights(self):
        model = self.policy.load_model()
        shapes = [part.shape for layer in model for part in layer]
        again = self.improve.rebuild(self.improve.flatten(model), shapes)
        for old, new in zip(model, again):
            for a, b in zip(old, new):
                np.testing.assert_array_equal(a, b)

    def test_moves_toward_faster_weights(self):
        # 공장 대신 정답이 있는 문제를 준다. 가중치가 모두 1일 때 가장 빨리 끝난다고 하자.
        def pretend(job):
            model, _, _ = job
            return 300 + 10 * float(((self.improve.flatten(model) - 1) ** 2).sum())
        original, self.improve.finish_ticks = self.improve.finish_ticks, pretend
        self.addCleanup(setattr, self.improve, "finish_ticks", original)
        model = [(np.zeros((2, 2)), np.zeros(2))]
        better = self.improve.improve(model, 60, SameProcess, np.random.default_rng(0), rate=0.1,
                                      report=lambda text: None)
        self.assertLess(np.abs(self.improve.flatten(better) - 1).max(), 0.3)

    def test_test_seeds_are_never_used_for_training(self):
        test_seeds = set(range(9000, 9100))
        self.assertFalse(test_seeds & set(self.improve.CHECK_SEEDS))
        self.assertGreater(self.improve.FIRST_TRAIN_SEED, max(test_seeds))


if __name__ == "__main__":
    unittest.main()
