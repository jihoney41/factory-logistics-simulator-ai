"""두 보관소에 같은 수의 캐리어를 배치하고 주문 완료 시간을 비교합니다."""
import argparse
from copy import deepcopy
from config import BUFFER_CAPACITY, MOVE_INTERVAL
from scenario import read_scenario
from simulation import create_from_data, update_simulation


def run_trial(scenario, per_buffer, limit):
    data = deepcopy(scenario)
    for buffer in data["보관소"]:
        buffer["초기대수"] = per_buffer
    state = create_from_data(data)
    for _ in range(limit):
        update_simulation(state, MOVE_INTERVAL)
        if state["finished"]:
            break
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="?", default="pizza_process.json")
    parser.add_argument("--limit", type=int, default=2000, help="조건별 최대 틱")
    args = parser.parse_args()
    try:
        data = read_scenario(args.scenario)
        if (len(data.get("보관소", [])) != 2 or data.get("캐리어시작점")
                or not data.get("목표수량") or not (data.get("가로라인") or data.get("세로라인"))):
            parser.error("보관소 두 곳에서만 시작하고 출고 목표가 있는 라인 배치를 선택하세요.")
        if args.limit < 1:
            parser.error("최대 틱은 양수여야 합니다.")
        print(f"{args.scenario} | 목표 {data['목표수량']}판 | 한도 {args.limit}틱")
        for count in range(1, BUFFER_CAPACITY + 1):
            state = run_trial(data, count, args.limit)
            ticks = state["ticks"]
            result = f"{ticks}틱 ({ticks * MOVE_INTERVAL:.1f}초)" if state["finished"] else "미완료"
            print(f"{len(state['carriers'])}대 | {state['shipped']}/{state['target']}판 | {result}")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
