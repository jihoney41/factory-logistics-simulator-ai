"""8개 라인에서 최단거리 방식과 ECT 방식을 비교합니다. 실행 시간 측정과 상세 검사는 별도로 진행합니다."""
import argparse
import csv
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter_ns

import controller
from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, update_simulation

ROOT = Path(__file__).resolve().parent
SCENARIO = SCENARIO_DIR / "pizza_eight_lanes.json"
POLICIES = ("nearest", "ect")


def prepare(data, count, orders, policy):
    settings = deepcopy(data)
    settings["목표수량"] = orders
    settings["설비선택"] = policy
    for buffer in settings["보관소"]:
        buffer["초기대수"] = count // 2
    return create_from_data(settings)


def inspect_choices(state, metrics):
    # 같은 시점, 같은 캐리어에서 두 기준의 목적지와 다음 한 칸을 비교한다.
    for c in state["carriers"]:
        pos = c["position"]
        exits = state["connections"].get(pos, [])
        if len(exits) < 2 or c["stage"] == 0 or c["work_done"]:
            continue
        metrics["분기판단"] += 1
        a, b = [controller.choose_process_access(state, c, p) for p in POLICIES]
        if a != b:
            metrics["목적지차이"] += 1
            if min(exits, key=state["distances"][a].get) != min(exits, key=state["distances"][b].get):
                metrics["방향차이"] += 1


def inspect_tick(state, metrics):
    inspect_choices(state, metrics)
    before = [(c["position"], c["stage"]) for c in state["carriers"]]
    machines = {m["position"]: m for m in state["machines"]}
    busy = {m["access"] for m in machines.values() if m["carrier_id"] is not None}
    metrics["작업틱합"] += sum(m["remaining"] > 0 for m in machines.values())
    update_simulation(state, MOVE_INTERVAL)
    stored = {i for b in state["buffers"] for i in b["carrier_ids"]}
    occupied = set()
    recipe = state["recipe"]
    shipments = 0
    for c, (pos, stage) in zip(state["carriers"], before):
        now = c["position"]
        if c["id"] in stored:
            continue
        assert now not in occupied, "레일 또는 설비 중복 점유"
        occupied.add(now)
        if pos in state["connections"]:
            # 접속점에 도착한 틱에 설비로 들어간 경우도 한 칸 이동으로 센다.
            arrival = machines[now]["access"] if now in machines else now
            if arrival == pos:
                metrics["레일대기틱"] += 1
            else:
                assert arrival in state["connections"][pos], "잘못된 이동"
                metrics["이동칸"] += 1
                if arrival in busy and stage < len(recipe) and state["machine_at"][arrival]["step"] == recipe[stage]:
                    metrics["점유접속점도착"] += 1
        elif pos in machines and now == pos and machines[pos]["remaining"] == 0:
            metrics["복귀대기틱"] += 1
        if c["stage"] > stage:
            machine = machines[pos] if pos in machines else state["machine_at"][now]
            assert c["stage"] == stage + 1 and machine["step"] == recipe[stage]
        elif c["stage"] < stage:
            assert stage == len(recipe) and c["stage"] == 0 and now in state["stage_goals"][-1]
            shipments += 1
    return shipments


def inspect_run(state, limit):
    metrics = dict.fromkeys(["분기판단", "목적지차이", "방향차이", "이동칸", "레일대기틱",
                             "복귀대기틱", "점유접속점도착", "작업틱합"], 0)
    while not state["finished"] and state["ticks"] < limit:
        previous = state["shipped"]
        shipped = inspect_tick(state, metrics)
        assert state["shipped"] == previous + shipped <= state["started"] <= state["target"]
    return metrics


def timed_run(state, limit):
    start = perf_counter_ns()
    while not state["finished"] and state["ticks"] < limit:
        update_simulation(state, MOVE_INTERVAL)
    return (perf_counter_ns() - start) / 1_000_000


def write_rows(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def trace_case(data, limit):
    """8대·8판에서 4번 캐리어와 처음 만나는 소스 레일의 상태를 매 틱 기록한다."""
    rows = []
    states = [prepare(data, 8, 8, p) for p in POLICIES]
    for _ in range(limit):
        for s in states:
            if s["finished"]:
                continue
            update_simulation(s, MOVE_INTERVAL)
            c = next(c for c in s["carriers"] if c["id"] == 4)
            pos = c["position"]
            decision = len(s["connections"].get(pos, [])) > 1 and 0 < c["stage"] < len(s["recipe"])
            goal = controller.choose_process_access(s, c, s["policy"]) if decision else ""
            row = {"정책": s["policy"], "틱": s["ticks"], "위치": pos, "완료단계": c["stage"],
                   "분기목적지": goal, "다음칸계획": controller.next_rail_cell(s, c) if decision else ""}
            for access in s["stage_goals"][1]:
                m = s["machine_at"][access]
                row[f"{access}점유ID"] = m["carrier_id"]
                row[f"{access}남은틱"] = m["remaining"]
            rows.append(row)
        if all(s["finished"] for s in states):
            break
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10000)
    parser.add_argument("--repeats", type=int, default=6)
    # 보고서의 원자료를 보존하도록 재실행 결과를 시각별로 분리한다.
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    parser.add_argument("--output", type=Path, default=ROOT / "report" / "ect" / run_id)
    args = parser.parse_args()
    if args.limit < 1 or args.repeats < 1:
        parser.error("최대 틱과 반복 횟수는 양수여야 합니다.")
    data = read_scenario(SCENARIO)
    rows, pairs, times = [], [], []
    for count in (2, 4, 6, 8):
        for orders in (8, 20, 50, 100):
            params = {"캐리어": count, "주문": orders}
            results = {}
            expected = {}
            for policy in POLICIES:
                state = prepare(data, count, orders, policy)
                metrics = inspect_run(state, args.limit)
                expected[policy] = state
                results[policy] = {
                    **params, "정책": policy, "최대틱": args.limit, "출고": state["shipped"],
                    "완료틱": state["ticks"] if state["finished"] else "",
                    "완료초": round(state["ticks"] * MOVE_INTERVAL, 3) if state["finished"] else "",
                    **metrics
                }
            samples = {p: [] for p in POLICIES}
            for i in range(args.repeats):
                for policy in (POLICIES if i % 2 == 0 else POLICIES[::-1]):
                    state = prepare(data, count, orders, policy)
                    elapsed = timed_run(state, args.limit)
                    assert state == expected[policy], "동일 조건 재실행 결과 불일치"
                    samples[policy].append(elapsed)
                    times.append({**params, "정책": policy, "반복": i+1, "실행ms": round(elapsed, 6)})
            for p in POLICIES:
                results[p]["실행중앙값ms"] = round(median(samples[p]), 4)
                rows.append(results[p])
            a, b = [results[p]["완료틱"] for p in POLICIES]
            pairs.append({**params, "최단거리틱": a, "ECT틱": b,
                          "절감틱": a-b if a and b else "",
                          "개선율퍼센트": round(100*(a-b)/a, 4) if a and b else ""})
            print(count, orders, a or "-", b or "-", flush=True)
    args.output.mkdir(exist_ok=True, parents=True)
    write_rows(args.output / "runs.csv", rows)
    write_rows(args.output / "comparison.csv", pairs)
    write_rows(args.output / "timings.csv", times)
    write_rows(args.output / "trace.csv", trace_case(data, args.limit))
    print(args.output)


if __name__ == "__main__":
    main()
