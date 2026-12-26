"""1단계: AI가 ECT의 설비 선택을 보고 따라 하도록 훈련합니다."""
import argparse
from statistics import mean

import numpy as np

import ai_policy
import controller
from config import MOVE_INTERVAL
from experiment_random import random_faults, run_trial
from scenario import read_scenario
from simulation import create_from_data, observation, update_heading, update_simulation

# 훈련과 확인에 쓰는 고장 일정을 나눈다. 최종 시험용 9000~9099는 여기서 쓰지 않는다.
TRAIN_SEEDS = range(1000, 1060)
CHECK_SEEDS = range(5000, 5030)
MACHINES = 8


def collect(seeds, orders=30):
    """ECT로 공장을 돌리면서 갈림길마다 AI가 볼 숫자와 ECT의 선택을 기록한다."""
    inputs, masks, answers = [], [], []
    for seed in seeds:
        data = read_scenario("pizza_double.json")
        # 고장이 없는 날부터 잦은 날까지 고르게 경험하게 한다.
        schedule = random_faults(seed, seed % 5 * 6, orders) if seed % 5 else []
        state = create_from_data(data | {"목표수량": orders, "설비선택": "ect", "고장일정": schedule})
        while not state["finished"]:
            update_heading(state)
            visible = observation(state)
            for carrier in state["carriers"]:
                position = carrier["position"]
                if (not 0 < carrier["stage"] < len(state["recipe"])
                        or len(state["connections"].get(position, ())) < 2):
                    continue
                candidates = controller.reachable_goals(visible, position, carrier["stage"])
                if len(candidates) < 2:
                    continue
                choice = controller.choose_process_access(visible, carrier, "ect")
                rows = np.zeros((MACHINES, len(ai_policy.FEATURES)))
                rows[:len(candidates)] = ai_policy.features(visible, carrier, candidates)
                inputs.append(rows)
                masks.append([i < len(candidates) for i in range(MACHINES)])
                answers.append(candidates.index(choice))
            update_simulation(state, MOVE_INTERVAL)
    return np.array(inputs), np.array(masks), np.array(answers)


def new_model(rng, hidden=32):
    sizes = (len(ai_policy.FEATURES), hidden, hidden, 1)
    return [(rng.normal(0, np.sqrt(2 / a), (a, b)), np.zeros(b)) for a, b in zip(sizes, sizes[1:])]


def agreement(model, data):
    """ECT와 같은 설비를 고른 비율"""
    x, mask, answer = data
    return float((np.where(mask, ai_policy.scores(model, x), -np.inf).argmax(1) == answer).mean())


def imitation_slope(chance, answer):
    """ECT가 고른 설비의 점수가 가장 높아지게 하는 방향(교차 엔트로피)"""
    slope = chance.copy()
    slope[np.arange(len(answer)), answer] -= 1
    return slope


def train(model, data, rng, epochs, rate=0.003, batch=256, slope=imitation_slope):
    """slope가 알려 주는 방향으로 가중치를 조금씩 고친다(Adam)."""
    x, mask, answer = data
    params = [p.copy() for layer in model for p in layer]
    first = [np.zeros_like(p) for p in params]
    second = [np.zeros_like(p) for p in params]
    step = 0
    for epoch in range(epochs):
        speed = rate * (1 - epoch / epochs) + 1e-5
        order = rng.permutation(len(x))
        for start in range(0, len(x), batch):
            pick = order[start:start + batch]
            values = [x[pick]]
            for i in range(0, len(params) - 2, 2):
                values.append(np.maximum(0, values[-1] @ params[i] + params[i + 1]))
            raw = np.where(mask[pick], (values[-1] @ params[-2] + params[-1])[..., 0], -1e9)
            chance = np.exp(raw - raw.max(1, keepdims=True))
            chance /= chance.sum(1, keepdims=True)
            error = (slope(chance, answer[pick]) / len(pick))[..., None]
            slopes = [None] * len(params)
            for i in range(len(params) - 2, -1, -2):
                slopes[i] = np.tensordot(values[i // 2], error, axes=([0, 1], [0, 1]))
                slopes[i + 1] = error.sum((0, 1))
                error = (error @ params[i].T) * (values[i // 2] > 0)
            step += 1
            for p, g, m, v in zip(params, slopes, first, second):
                m += 0.1 * (g - m)
                v += 0.001 * (g * g - v)
                p -= speed * (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-8)
    return list(zip(params[::2], params[1::2]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epochs", type=int, default=40, help="기록 전체를 반복해서 보는 횟수")
    args = parser.parse_args()
    rng = np.random.default_rng(0)
    practice, check = collect(TRAIN_SEEDS), collect(CHECK_SEEDS)
    print(f"ECT의 선택 기록: 훈련용 {len(practice[2])}개, 확인용 {len(check[2])}개")
    model = new_model(rng)
    print(f"훈련 전 ECT와 같은 선택: {agreement(model, check):.1%}")
    model = train(model, practice, rng, args.epochs)
    print(f"훈련 후 ECT와 같은 선택: {agreement(model, check):.1%}")
    ai_policy.save_model(model, ai_policy.STEP1_PATH)
    ai_policy.use_model(ai_policy.load_model(ai_policy.STEP1_PATH))

    print(f"훈련에 쓰지 않은 고장 일정 {len(CHECK_SEEDS)}개로 공장을 돌린 결과")
    for policy in ("nearest", "ect", "ai"):
        states = [run_trial(policy, random_faults(seed, 12, 30)) for seed in CHECK_SEEDS]
        ticks = [s["ticks"] for s in states]
        print(f"  {policy:7} 완료 {sum(s['finished'] for s in states)}/{len(states)}  "
              f"평균 {mean(ticks):.1f}틱  최대 {max(ticks)}틱")


if __name__ == "__main__":
    main()
