"""중앙 교차로 배치에서 생산 설비 고장만 적용해 두 설비 선택 방식을 비교합니다."""
import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, pstdev

from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, update_simulation


SCHEDULES = (None, "fault_schedule_basic.json", "fault_schedule.json")
POLICIES = ("nearest", "ect")
SINGLE_TICKS = (20, 60, 100, 140, 180, 220)
# 이전 12건 실험의 발생 시점만 유지합니다. 90틱에는 서로 다른 두 설비가 고장 납니다.
REPEATED_TICKS = (14, 36, 62, 81, 90, 90, 122, 144, 180, 202, 220, 242)


def read_events(schedule):
    if schedule is None:
        return []
    if isinstance(schedule, list):
        return schedule
    events = read_scenario(SCENARIO_DIR / schedule).get("고장일정")
    if not isinstance(events, list):
        raise ValueError("고장일정 배열을 확인하세요.")
    return events


def comparison_cases(sweep=False):
    for schedule in SCHEDULES:
        yield "기본", schedule or "정상", read_events(schedule)
    if not sweep:
        return

    layout = read_scenario(SCENARIO_DIR / "pizza_crossovers.json")
    positions = sorted(tuple(m["위치"]) for m in layout["생산설비"])
    for x, y in positions:
        for tick in SINGLE_TICKS:
            yield "단일", f"{x},{y}@{tick}", [{"위치": [x, y], "발생틱": tick}]

    for seed in range(100):
        positions_by_tick = random.Random(seed).sample(positions, len(REPEATED_TICKS))
        events = [{"위치": list(pos), "발생틱": tick}
                  for pos, tick in zip(positions_by_tick, REPEATED_TICKS)]
        yield "반복", f"seed-{seed}", events


def run_trial(schedule, policy, limit=10_000):
    data = read_scenario(SCENARIO_DIR / "pizza_crossovers.json")
    data["설비선택"] = policy
    data["고장일정"] = read_events(schedule)
    state = create_from_data(data)
    peak = 0
    shipments = []
    while not state["finished"] and state["ticks"] < limit:
        update_simulation(state, MOVE_INTERVAL)
        peak = max(peak, len(state["faults"]))
        # 여러 출고 설비에서 한 틱에 두 판 이상 나올 수 있습니다.
        shipments.extend([state["ticks"]] * (state["shipped"] - len(shipments)))
    state["shipment_ticks"] = shipments
    return state, peak


def compare(sweep=False, limit=10_000):
    rows = []
    for group, case, events in comparison_cases(sweep):
        # 위치와 발생 시점은 두 정책이 공유하고 시뮬레이션 상태는 매번 초기화합니다.
        schedule = " ".join(f"{e['위치'][0]},{e['위치'][1]}@{e['발생틱']}" for e in events)
        for policy in POLICIES:
            state, peak = run_trial(events, policy, limit)
            rows.append({
                "구분": group, "조건": case, "정책": policy, "고장일정": schedule,
                "발생건수": sum(e["사건"] == "고장" for e in state["fault_log"]),
                "최대동시고장": peak, "출고수": state["shipped"], "목표": state["target"],
                "경과틱": state["ticks"],
                "완료틱": state["ticks"] if state["finished"] else None,
                "출고시점": " ".join(map(str, state["shipment_ticks"])),
            })
    return rows


def print_results(rows):
    groups = defaultdict(dict)
    for row in rows:
        if row["구분"] == "기본":
            ticks = row["완료틱"]
            result = (f"{ticks}틱 ({ticks * MOVE_INTERVAL:.1f}초)" if ticks is not None
                      else f"{row['경과틱']}틱까지 미완료")
            print(f"{row['조건']}  {row['정책']:7}  출고 {row['출고수']}/{row['목표']}  "
                  f"동시 고장 최대 {row['최대동시고장']}건  {result}  출고 틱 [{row['출고시점']}]")
        else:
            pair = groups[row["구분"]].setdefault(row["조건"], {})
            pair[row["정책"]] = row["완료틱"]

    for group, cases in groups.items():
        pairs = [(p["nearest"], p["ect"]) for p in cases.values()
                 if p["nearest"] is not None and p["ect"] is not None]
        print(f"{group} 고장 {len(cases)}조건 중 두 방식 모두 완료 {len(pairs)}조건")
        for policy in POLICIES:
            missing = sum(p[policy] is None for p in cases.values())
            print(f"  {policy} 미완료 {missing}건")
        if pairs:
            for policy, ticks in zip(POLICIES, zip(*pairs)):
                print(f"  {policy} 평균 {mean(ticks):.2f}틱, 표준편차 {pstdev(ticks):.2f}틱")
            print(f"  최단거리 우세 {sum(a < b for a, b in pairs)} / "
                  f"동률 {sum(a == b for a, b in pairs)} / ECT 우세 {sum(a > b for a, b in pairs)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sweep", action="store_true", help="단일 96개와 반복 100개 조건 추가")
    parser.add_argument("--csv", type=Path, help="조건별 출고 기록을 저장할 CSV 경로")
    args = parser.parse_args()
    rows = compare(args.sweep)
    print_results(rows)
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
