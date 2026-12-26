"""훈련과 확인에 쓰지 않은 무작위 고장 일정으로 최단거리, ECT, AI를 비교합니다."""
import argparse
import csv
from pathlib import Path
from statistics import mean, stdev

from experiment_random import random_faults, run_trial

TEST_SEEDS = range(9000, 9100)
POLICIES = ("nearest", "ect", "ai")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--faults", type=int, default=12, help="일정마다 낼 고장 건수")
    parser.add_argument("--orders", type=int, default=30, help="주문 수")
    parser.add_argument("--csv", type=Path, help="일정별 완료 틱을 저장할 CSV 경로")
    args = parser.parse_args()
    if args.faults < 0 or args.orders < 1:
        parser.error("고장 건수는 0 이상, 주문 수는 1 이상이어야 합니다.")
    rows = []
    for seed in TEST_SEEDS if args.faults else TEST_SEEDS[:1]:
        schedule = random_faults(seed, args.faults, args.orders) if args.faults else []
        states = {p: run_trial(p, schedule, args.orders) for p in POLICIES}
        rows.append({"시드": seed} | {p: s["ticks"] if s["finished"] else None for p, s in states.items()})
    print(f"주문 {args.orders}판, 고장 {args.faults}건, 일정 {len(rows)}개")
    for policy in POLICIES:
        done = [r[policy] for r in rows if r[policy] is not None]
        print(f"  {policy:7} 완료 {len(done)}/{len(rows)}"
              + (f"  평균 {mean(done):.1f}틱  최대 {max(done)}틱" if done else ""))
    for rival in ("nearest", "ect"):
        gaps = [r["ai"] - r[rival] for r in rows if None not in (r["ai"], r[rival])]
        if len(gaps) < 2:
            continue
        error = 1.96 * stdev(gaps) / len(gaps) ** 0.5
        print(f"  AI 대 {rival:7} 승 {sum(g < 0 for g in gaps)} / 무 {sum(g == 0 for g in gaps)} / "
              f"패 {sum(g > 0 for g in gaps)}  평균 차이 {mean(gaps):+.1f}틱 (95% 구간 ±{error:.1f})")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
