"""무작위 고장이 재현되고, 제어기가 고장 난 순간까지는 일정을 모르는지 검증한다."""
import unittest

import experiment_random
from config import MOVE_INTERVAL
from scenario import read_scenario
from simulation import create_from_data, observation, update_simulation


def setup(schedule, policy):
    return create_from_data(read_scenario("pizza_double.json")
                            | {"설비선택": policy, "고장일정": schedule})


class RandomFaultTests(unittest.TestCase):
    def test_schedule_is_random_but_reproducible(self):
        first = experiment_random.random_faults(1, 12, 16)
        self.assertEqual(first, experiment_random.random_faults(1, 12, 16))
        self.assertNotEqual(first, experiment_random.random_faults(2, 12, 16))
        self.assertEqual(len(first), 12)
        for event in first:
            self.assertTrue(20 <= event["복구틱"] - event["발생틱"] <= 40)
        for seed in range(50):
            create_from_data(read_scenario("pizza_double.json")
                             | {"고장일정": experiment_random.random_faults(seed, 40, 16)})

    def test_controller_learns_of_a_fault_only_when_it_happens(self):
        for policy in ("nearest", "ect"):
            for seed in range(5):
                with self.subTest(policy=policy, seed=seed):
                    schedule = experiment_random.random_faults(seed, 12, 16)
                    first = schedule[0]["발생틱"]
                    broken, normal = setup(schedule, policy), setup([], policy)
                    for tick in range(first):
                        # 첫 고장 직전까지는 고장이 없는 공장과 보이는 정보가 모두 같다.
                        self.assertEqual(observation(broken), observation(normal))
                        update_simulation(broken, MOVE_INTERVAL)
                        update_simulation(normal, MOVE_INTERVAL)
                    # 고장 난 틱에는 바로 보이지만 복구 시점은 알려 주지 않는다.
                    seen = observation(broken)["faults"]
                    self.assertEqual(seen[tuple(schedule[0]["위치"])],
                                     {"start": first, "estimate": None})
                    self.assertFalse(observation(normal)["faults"])


if __name__ == "__main__":
    unittest.main()
