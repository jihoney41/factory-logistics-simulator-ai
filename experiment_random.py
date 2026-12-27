"""두 배 규모 배치에서 같은 무작위 고장을 두 설비 선택 방식에 적용해 비교합니다."""
import argparse
import csv
from pathlib import Path
from statistics import mean

import faults
from config import MOVE_INTERVAL
from scenario import read_scenario
from simulation import create_from_data, update_simulation


POLICIES = ("nearest", "ect")


def random_faults(seed, count, orders):
    positions = [tuple(m["위치"]) for m in read_scenario("pizza_double.json")["생산설비"]]
    return faults.random_schedule(positions, count, 12 * orders, seed)


def run_trial(policy, schedule, orders=30, limit=5_000):
    data = read_scenario("pizza_double.json")
    state = create_from_data(data | {"목표수량": orders, "설비선택": policy, "고장일정": schedule})
    while not state["finished"] and state["ticks"] < limit:
        update_simulation(state, MOVE_INTERVAL)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100, help="무작위 고장 일정 수")
    parser.add_argument("--faults", type=int, default=12, help="일정마다 낼 고장 건수")
    parser.add_argument("--orders", type=int, default=30, help="주문 수")
    parser.add_argument("--csv", type=Path, help="일정별 결과를 저장할 CSV 경로")
    args = parser.parse_args()
    if min(args.seeds, args.faults, args.orders) < 1:
        parser.error("일정 수, 고장 건수, 주문 수는 1 이상이어야 합니다.")
    for policy in POLICIES:
        print(f"{policy:7} 고장 없음  {run_trial(policy, [], args.orders)['ticks']}틱")
    rows = []
    for seed in range(args.seeds):
        schedule = random_faults(seed, args.faults, args.orders)
        for policy in POLICIES:
            state = run_trial(policy, schedule, args.orders)
            rows.append({"시드": seed, "정책": policy, "출고수": state["shipped"],
                         "발생한고장": sum(e["사건"] == "고장" for e in state["fault_log"]),
                         "완료틱": state["ticks"] if state["finished"] else None})
    for policy in POLICIES:
        done = [r["완료틱"] for r in rows if r["정책"] == policy and r["완료틱"] is not None]
        text = f"{policy:7} 무작위 고장  완료 {len(done)}/{args.seeds}"
        if done:
            text += f"  평균 {mean(done):.1f}틱  최소 {min(done)}틱  최대 {max(done)}틱"
        print(text)
    pairs = [(a["완료틱"], b["완료틱"]) for a, b in zip(rows[::2], rows[1::2])
             if a["완료틱"] is not None and b["완료틱"] is not None]
    print(f"최단거리 우세 {sum(a < b for a, b in pairs)} / 동률 {sum(a == b for a, b in pairs)} / "
          f"ECT 우세 {sum(a > b for a, b in pairs)}")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
