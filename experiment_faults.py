"""중앙 교차로 배치에서 고장 일정만 바꿔 설비 선택 방식을 비교한다."""
from config import MOVE_INTERVAL
from scenario import SCENARIO_DIR, read_scenario
from simulation import create_from_data, update_simulation


SCHEDULES = (None, "fault_schedule_basic.json", "fault_schedule.json")


def run_trial(schedule, policy, limit=10_000):
    data = read_scenario(SCENARIO_DIR / "pizza_crossovers.json")
    data["설비선택"] = policy
    data["고장일정"] = (
        read_scenario(SCENARIO_DIR / schedule)["고장일정"] if schedule else []
    )
    state = create_from_data(data)
    peak = 0
    while not state["finished"] and state["ticks"] < limit:
        update_simulation(state, MOVE_INTERVAL)
        peak = max(peak, len(state["faults"]))
    return state, peak


def main():
    for schedule in SCHEDULES:
        print(schedule or "고장 없음")
        for policy in ("nearest", "ect"):
            state, peak = run_trial(schedule, policy)
            ticks = state["ticks"]
            result = (f"{ticks}틱 ({ticks * MOVE_INTERVAL:.1f}초)"
                      if state["finished"] else f"{ticks}틱까지 미완료")
            print(f"  {policy:7} | 출고 {state['shipped']}/{state['target']} | "
                  f"동시 고장 최대 {peak}건 | {result}")


if __name__ == "__main__":
    main()
