"""훈련에 쓰지 않은 고장 일정으로 최단거리, ECT, 대기열 규칙, AI의 완료 시간을 비교합니다."""
import argparse
import csv
from multiprocessing import Pool
from pathlib import Path
from statistics import mean, stdev

import controller
from config import MOVE_INTERVAL
from experiment_random import random_faults, run_trial
from scenario import read_scenario
from simulation import create_from_data, observation, update_heading, update_simulation

POLICIES = ("nearest", "ect", "queue", "ai")
FIRST_TEST_SEED = 9000


def finish(job):
    policy, seed, faults, orders = job
    schedule = random_faults(seed, faults, orders) if faults else []
    state = run_trial(policy, schedule, orders)
    return state["ticks"] if state["finished"] else None


def compare_choices(job):
    """AI로 공장을 돌리면서 갈림길마다 같은 상황에서 ECT라면 어디로 보냈을지 함께 기록한다."""
    import ai_policy
    seed, faults, orders = job
    schedule = random_faults(seed, faults, orders) if faults else []
    state = create_from_data(read_scenario("pizza_double.json") | {
        "목표수량": orders, "설비선택": "ai", "고장일정": schedule})
    total, different = 0, []
    while not state["finished"]:
        before = state["heading"]
        update_heading(state)
        visible = observation(state)
        for carrier in state["carriers"]:
            position = carrier["position"]
            if not 0 < carrier["stage"] < len(state["recipe"]) or len(state["connections"].get(position, ())) < 2:
                continue
            candidates = controller.reachable_goals(visible, position, carrier["stage"])
            if len(candidates) < 2:
                continue
            total += 1
            picks = [controller.choose_process_access(visible, carrier, policy) for policy in ("ect", "ai")]
            if picks[0] != picks[1]:
                rows = ai_policy.features(visible, carrier, picks)
                # 이동 거리, 남은 작업, 같은 설비로 가는 수, 그중 더 가까운 수를 원래 단위로 되돌린다.
                different.append((rows[:, :4] * (20, 20, 4, 4)).tolist())
        state["heading"] = before  # 기록 때문에 실제 진행이 달라지지 않게 되돌린다.
        update_simulation(state, MOVE_INTERVAL)
    return total, different, state["ticks"]


def report_choices(results):
    total = sum(count for count, _, _ in results)
    different = [pair for _, pairs, _ in results for pair in pairs]
    print(f"  갈림길 {total}번 중 AI와 ECT가 다르게 고른 경우 {len(different)}번({len(different) / total:.1%})")
    if not different:
        return
    print("  다르게 골랐을 때 고른 설비의 평균 (ECT의 선택 → AI의 선택)")
    for i, name in enumerate(("이동 거리(틱)", "남은 작업(틱)", "그 설비로 가던 다른 캐리어(대)", "그중 더 가까운 캐리어(대)")):
        print(f"    {name}: {mean(pair[0][i] for pair in different):.1f} → {mean(pair[1][i] for pair in different):.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100, help="고장 일정 수")
    parser.add_argument("--first", type=int, default=FIRST_TEST_SEED, help="첫 고장 일정 번호")
    parser.add_argument("--faults", type=int, default=12, help="일정마다 낼 고장 건수")
    parser.add_argument("--orders", type=int, default=30, help="주문 수")
    parser.add_argument("--workers", type=int, default=4, help="동시에 돌릴 공장 수")
    parser.add_argument("--csv", type=Path, help="일정별 결과를 저장할 CSV 경로")
    parser.add_argument("--choices", action="store_true", help="완료 시간 대신 AI와 ECT의 설비 선택을 비교")
    args = parser.parse_args()
    if min(args.seeds, args.orders, args.workers) < 1 or args.faults < 0:
        parser.error("일정 수, 주문 수, 동시 실행 수는 1 이상, 고장 건수는 0 이상이어야 합니다.")

    seeds = range(args.first, args.first + args.seeds)
    if args.choices:
        print(f"고장 일정 {seeds[0]}~{seeds[-1]}, 고장 {args.faults}건, 주문 {args.orders}판")
        with Pool(args.workers) as pool:
            report_choices(pool.map(compare_choices, [(seed, args.faults, args.orders) for seed in seeds]))
        return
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
    for rival in ("ect", "queue"):
        gaps = [r - a for r, a in zip(results[rival], results["ai"]) if None not in (r, a)]
        print(f"  AI와 {rival}: AI 우세 {sum(g > 0 for g in gaps)} / 동률 {sum(g == 0 for g in gaps)} / "
              f"{rival} 우세 {sum(g < 0 for g in gaps)} / 비교 불가 {len(seeds) - len(gaps)}")
        if len(gaps) > 1:
            error = 1.96 * stdev(gaps) / len(gaps) ** 0.5
            print(f"    AI가 줄인 시간: 평균 {mean(gaps):.1f}틱 (95% 구간 {mean(gaps) - error:.1f}~{mean(gaps) + error:.1f}틱)")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["시드", "고장건수", "주문수", *POLICIES])
            writer.writerows([seed, args.faults, args.orders, *row] for seed, *row in zip(seeds, *results.values()))


if __name__ == "__main__":
    main()
