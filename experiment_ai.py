"""훈련에 쓰지 않은 고장 일정으로 최단거리, ECT, AI의 완료 시간을 비교합니다."""
import argparse
import csv
from multiprocessing import Pool
from pathlib import Path
from statistics import mean, stdev

from experiment_random import random_faults, run_trial

POLICIES = ("nearest", "ect", "ai")
FIRST_TEST_SEED = 9000


def finish(job):
    policy, seed, faults, orders = job
    schedule = random_faults(seed, faults, orders) if faults else []
    state = run_trial(policy, schedule, orders)
    return state["ticks"] if state["finished"] else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100, help="고장 일정 수")
    parser.add_argument("--first", type=int, default=FIRST_TEST_SEED, help="첫 고장 일정 번호")
    parser.add_argument("--faults", type=int, default=12, help="일정마다 낼 고장 건수")
    parser.add_argument("--orders", type=int, default=30, help="주문 수")
    parser.add_argument("--workers", type=int, default=4, help="동시에 돌릴 공장 수")
    parser.add_argument("--csv", type=Path, help="일정별 결과를 저장할 CSV 경로")
    args = parser.parse_args()
    if min(args.seeds, args.orders, args.workers) < 1 or args.faults < 0:
        parser.error("일정 수, 주문 수, 동시 실행 수는 1 이상, 고장 건수는 0 이상이어야 합니다.")

    seeds = range(args.first, args.first + args.seeds)
    jobs = [(policy, seed, args.faults, args.orders) for policy in POLICIES for seed in seeds]
    with Pool(args.workers) as pool:
        ticks = pool.map(finish, jobs)
    results = {policy: ticks[i * len(seeds):(i + 1) * len(seeds)] for i, policy in enumerate(POLICIES)}

    print(f"고장 일정 {seeds[0]}~{seeds[-1]}, 고장 {args.faults}건, 주문 {args.orders}판")
    for policy, values in results.items():
        done = [t for t in values if t is not None]
        text = f"  {policy:7} 완료 {len(done)}/{len(values)}"
        if done:
            text += f"  평균 {mean(done):.1f}틱  최소 {min(done)}틱  최대 {max(done)}틱"
        print(text)
    # 같은 고장 일정끼리 짝지어 비교한다. 한쪽이라도 끝내지 못한 일정은 따로 센다.
    gaps = [e - a for e, a in zip(results["ect"], results["ai"]) if None not in (e, a)]
    print(f"  AI 우세 {sum(g > 0 for g in gaps)} / 동률 {sum(g == 0 for g in gaps)} / "
          f"ECT 우세 {sum(g < 0 for g in gaps)} / 비교 불가 {len(seeds) - len(gaps)}")
    if len(gaps) > 1:
        error = 1.96 * stdev(gaps) / len(gaps) ** 0.5
        print(f"  AI가 줄인 시간: 평균 {mean(gaps):.1f}틱 (95% 구간 {mean(gaps) - error:.1f}~{mean(gaps) + error:.1f}틱)")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["시드", "고장건수", "주문수", *POLICIES])
            writer.writerows([seed, args.faults, args.orders, *row] for seed, *row in zip(seeds, *results.values()))


if __name__ == "__main__":
    main()
