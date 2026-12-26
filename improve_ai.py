"""2단계: 공장을 실제로 돌려 본 완료 시간을 기준으로 AI를 더 훈련합니다."""
import argparse
from multiprocessing import Pool
from statistics import mean

import numpy as np

import ai_policy
from experiment_random import random_faults, run_trial

# 훈련과 확인에 쓰는 고장 일정을 나눈다. 최종 시험용 9000~9099는 여기서 쓰지 않는다.
FIRST_TRAIN_SEED = 10_000
CHECK_SEEDS = range(5000, 5060)
ORDERS = 30
LIMIT = 1_500


def flatten(model):
    """층마다 나뉜 가중치와 편향을 한 줄로 이어 붙인다."""
    return np.concatenate([part.ravel() for layer in model for part in layer])


def rebuild(vector, shapes):
    """한 줄로 이은 숫자를 원래 층 모양으로 되돌린다."""
    parts, start = [], 0
    for shape in shapes:
        size = int(np.prod(shape))
        parts.append(vector[start:start + size].reshape(shape))
        start += size
    return list(zip(parts[::2], parts[1::2]))


def finish_ticks(job):
    """한 모델로 고장 일정 하나를 끝까지 돌려 완료 틱을 잰다. 끝내지 못하면 한도를 돌려준다."""
    model, seed, count = job
    ai_policy.use_model(model)
    return run_trial("ai", random_faults(seed, count, ORDERS), ORDERS, LIMIT)["ticks"]


def improve(model, rounds, pool, rng, pairs=16, seeds=8, spread=0.1, rate=0.05, every=10, report=print):
    """가중치를 양쪽으로 조금씩 흔들어 공장을 돌려 보고, 더 빨리 끝난 쪽으로 옮긴다(진화 전략, Adam)."""
    shapes = [part.shape for layer in model for part in layer]
    center = flatten(model)
    first, second = np.zeros_like(center), np.zeros_like(center)

    def check(vector):
        jobs = [(rebuild(vector, shapes), seed, 12) for seed in CHECK_SEEDS]
        return mean(pool.map(finish_ticks, jobs))

    best, best_ticks = center.copy(), check(center)
    report(f"  시작: 확인용 평균 {best_ticks:.1f}틱")
    for step in range(1, rounds + 1):
        # 매번 새로운 고장 일정을 쓰고, 고장이 없는 날부터 잦은 날까지 섞는다.
        start = FIRST_TRAIN_SEED + (step - 1) * seeds
        days = [(seed, seed % 5 * 6) for seed in range(start, start + seeds)]
        noise = rng.standard_normal((pairs, len(center)))
        jobs = [(rebuild(center + sign * spread * push, shapes), seed, count)
                for push in noise for sign in (1, -1) for seed, count in days]
        ticks = np.array(pool.map(finish_ticks, jobs, chunksize=4), float).reshape(pairs, 2, seeds)
        faster = (ticks[:, 1] - ticks[:, 0]).mean(1)  # 양수면 더한 쪽이 더 빨리 끝났다.
        slope = faster / (faster.std() + 1e-8) @ noise / pairs
        first += 0.1 * (slope - first)
        second += 0.01 * (slope ** 2 - second)
        speed = rate * (1 - (step - 1) / rounds)
        center += speed * (first / (1 - 0.9 ** step)) / (np.sqrt(second / (1 - 0.99 ** step)) + 1e-8)
        if step % every == 0 or step == rounds:
            now = check(center)
            report(f"  {step}번째: 훈련 평균 {ticks.mean():.1f}틱, 확인용 평균 {now:.1f}틱")
            if now < best_ticks:
                best, best_ticks = center.copy(), now
    return rebuild(best, shapes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=80, help="가중치를 고치는 횟수")
    parser.add_argument("--workers", type=int, default=4, help="동시에 돌릴 공장 수")
    args = parser.parse_args()
    if min(args.rounds, args.workers) < 1:
        parser.error("횟수와 동시 실행 수는 1 이상이어야 합니다.")
    model = ai_policy.load_model(ai_policy.STAGE1_PATH)
    with Pool(args.workers) as pool:
        model = improve(model, args.rounds, pool, np.random.default_rng(0))
    ai_policy.save_model(model)
    print(f"저장: {ai_policy.MODEL_PATH.name}")


if __name__ == "__main__":
    main()
