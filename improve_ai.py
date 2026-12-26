"""2단계: 같은 상황에서 설비마다 끝까지 돌려 보고, 더 빨리 끝난 선택을 배우도록 훈련합니다."""
import argparse
import random
from multiprocessing import Pool

import numpy as np

import ai_policy
import controller
import train_ai
from config import MOVE_INTERVAL
from experiment_random import random_faults
from scenario import read_scenario
from simulation import create_from_data, observation, update_heading, update_simulation

MACHINES = train_ai.MACHINES
ORDERS = 30


def copy_state(state):
    """바뀌는 부분만 복사한다. 레일과 거리표는 함께 쓴다."""
    new = dict(state)
    new["carriers"] = [dict(c) for c in state["carriers"]]
    new["machines"] = [dict(m) for m in state["machines"]]
    new["machine_at"] = {m["access"]: m for m in new["machines"]}
    new["outlets"] = [dict(o) for o in state["outlets"]]
    new["buffers"] = [b | {"carrier_ids": list(b["carrier_ids"])} for b in state["buffers"]]
    for key in ("faults", "heading", "assigned"):
        new[key] = dict(state[key])
    new["fault_log"] = []
    new["_events"] = {}
    return new


def draw_future(state, rng, rate, last_tick):
    """실제 일정을 버리고 앞으로의 고장과 복구를 새로 뽑는다. 훈련에서도 미래를 엿보지 않기 위해서다."""
    now, events = state["ticks"], {}
    ready = {m["position"]: now for m in state["machines"]}

    def repair(pos, end):
        ready[pos] = end
        events.setdefault(end, {})[pos] = (False, None)

    for pos, fault in state["faults"].items():
        shortest = max(20, now - fault["start"] + 1)
        repair(pos, fault["start"] + rng.randint(shortest, max(shortest, 40)))
    for tick in range(now + 1, last_tick + 1):
        if rng.random() < rate:
            candidates = [pos for pos in ready if ready[pos] < tick]
            pos = rng.choice(candidates)
            events.setdefault(tick, {})[pos] = (True, None)
            repair(pos, tick + rng.randint(20, 40))
    state["_events"] = events


def cost(state, limit=1500):
    """마지막 출고 틱에 평균 출고 틱을 조금 더한다. 끝난 시각이 같으면 앞서 나온 쪽이 낫다."""
    shipped, ticks = state["shipped"], []
    while not state["finished"] and state["ticks"] < limit:
        update_simulation(state, MOVE_INTERVAL)
        ticks += [state["ticks"]] * (state["shipped"] - shipped)
        shipped = state["shipped"]
    return state["ticks"] + 0.5 * sum(ticks) / max(1, len(ticks))


def explore(job):
    """한 번의 생산에서 갈림길을 골라, 후보 설비마다 같은 미래들을 끝까지 돌린 비용을 기록한다."""
    seed, policy, chance, futures = job
    rng = random.Random(seed)
    count = rng.randint(0, 20)
    state = create_from_data(read_scenario("pizza_double.json") | {
        "목표수량": ORDERS, "설비선택": policy, "고장일정": random_faults(seed, count, ORDERS) if count else []})
    records = []
    while not state["finished"]:
        update_heading(state)
        visible = observation(state)
        for carrier in state["carriers"]:
            position = carrier["position"]
            if (not 0 < carrier["stage"] < len(state["recipe"])
                    or len(state["connections"].get(position, ())) < 2 or rng.random() > chance):
                continue
            candidates = controller.reachable_goals(visible, position, carrier["stage"])
            if len(candidates) < 2:
                continue
            total = np.zeros(MACHINES)
            for _ in range(futures):
                future = copy_state(state)
                draw_future(future, rng, count / (12 * ORDERS), 12 * ORDERS)
                for i, goal in enumerate(candidates):
                    trial = copy_state(future)
                    trial["_events"] = {t: dict(e) for t, e in future["_events"].items()}
                    trial["assigned"][carrier["id"]] = (carrier["stage"], goal)
                    total[i] += cost(trial)
            rows = np.zeros((MACHINES, len(ai_policy.FEATURES)))
            rows[:len(candidates)] = ai_policy.features(visible, carrier, candidates)
            choice = controller.choose_process_access(visible, carrier, policy)
            records.append((rows, [i < len(candidates) for i in range(MACHINES)],
                            total / futures, candidates.index(choice)))
        update_simulation(state, MOVE_INTERVAL)
    return records


def collect(seeds, policy="ect", chance=0.03, futures=8, workers=4):
    with Pool(workers) as pool:
        jobs = [(seed, policy, chance, futures) for seed in seeds]
        records = [r for group in pool.imap(explore, jobs) for r in group]
    return tuple(np.array(column) for column in zip(*records))


def cost_slope(chance, extra):
    """끝까지 돌렸을 때 더 오래 걸린 설비를 덜 고르게 하는 방향"""
    return chance * (extra - (chance * extra).sum(1, keepdims=True))


def improve(model, data, rng, epochs=60, rate=0.001):
    """지금 고르는 설비와 비교해 각 후보가 더 걸리는 틱을 구하고, 그 평균이 줄도록 고친다."""
    x, mask, costs, choice = data
    extra = costs - costs[np.arange(len(choice)), choice][:, None]
    extra = np.where(mask, np.clip(extra, -15, 15), 0)
    return train_ai.train(model, (x, mask, extra), rng, epochs, rate, 128, cost_slope)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, help="동시에 돌릴 프로세스 수")
    args = parser.parse_args()
    model = ai_policy.load_model(ai_policy.STEP1_PATH)
    parts = []
    # 처음에는 ECT로, 다음에는 나아진 AI로 나머지 생산을 이어 가며 비용을 잰다.
    for number, (seeds, policy) in enumerate(((range(20010, 20250), "ect"), (range(30000, 30150), "ai")), 1):
        parts.append(collect(seeds, policy, chance=0.02, workers=args.workers))
        data = tuple(np.concatenate(columns) for columns in zip(*parts))
        print(f"{number}차: 갈림길 {len(data[0])}곳의 비교 기록으로 훈련")
        model = improve(model, data, np.random.default_rng(0))
        ai_policy.save_model(model)
        model = ai_policy.load_model()
        ai_policy.use_model(model)


if __name__ == "__main__":
    main()
