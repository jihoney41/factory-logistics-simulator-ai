"""고장 일정은 엔진만 보관한다. 위치는 (열, 행), 시간은 시뮬레이션 틱이다."""
import csv
import random
from datetime import datetime
from pathlib import Path

from config import AUTO_REPAIR_TICKS, CONVEYOR, MACHINE
from scenario import coordinate


def initialize(state, schedule, *, allow_rail_faults=False):
    # 기존 레일 우회 규칙의 회귀 검사에서만 명시적으로 허용합니다.
    state["fault_targets"] = (MACHINE, CONVEYOR) if allow_rail_faults else (MACHINE,)
    state["faults"] = {}
    state["fault_log"] = []
    state["scheduled"] = schedule is not None
    state["_events"] = {}
    if schedule is None:
        return
    if not isinstance(schedule, list):
        raise ValueError("고장일정은 배열로 입력하세요.")
    intervals = {}
    grid = state["grid"]
    for i, item in enumerate(schedule, 1):
        label = f"고장일정 {i}번"
        if not isinstance(item, dict):
            raise ValueError(f"{label} 설정을 확인하세요.")
        pos = coordinate(item.get("위치"), label, len(grid))
        if grid[pos[1]][pos[0]] not in state["fault_targets"]:
            targets = "레일 또는 생산 설비" if allow_rail_faults else "생산 설비"
            raise ValueError(f"{label} {pos}은 고장 대상이 아닙니다. {targets} 위치를 지정하세요.")
        start, end = item.get("발생틱"), item.get("복구틱")
        if type(start) is int and "복구틱" not in item:
            end = start + AUTO_REPAIR_TICKS
        estimate = item.get("예상복구범위")
        if type(start) is not int or type(end) is not int or not 1 <= start < end:
            raise ValueError(f"{label} 발생틱과 복구틱은 1 이상의 정수이며 복구가 더 늦어야 합니다.")
        if estimate is not None and (not isinstance(estimate, list) or len(estimate) != 2
                or any(type(t) is not int for t in estimate)
                or not 1 <= estimate[0] <= end - start <= estimate[1]):
            raise ValueError(f"{label} 예상복구범위는 실제 소요 틱을 포함한 [최소, 최대]입니다.")
        periods = intervals.setdefault(pos, [])
        if any(start <= b and a <= end for a, b in periods):
            raise ValueError(f"{label} 같은 위치의 고장·복구 시점이 겹칩니다.")
        periods.append((start, end))
        state["_events"].setdefault(start, {})[pos] = (True, tuple(estimate) if estimate else None)
        state["_events"].setdefault(end, {})[pos] = (False, None)


def random_schedule(positions, count, last_tick, seed):
    """발생 시점, 설비, 복구까지 걸리는 시간(20~40틱)을 무작위로 정한다. 시드가 같으면 일정도 같다."""
    rng = random.Random(seed)
    positions = sorted(positions)
    ready = dict.fromkeys(positions, 0)
    schedule = []
    for start in sorted(rng.randint(1, last_tick) for _ in range(count)):
        candidates = [pos for pos in positions if ready[pos] < start]
        if not candidates:
            continue
        pos = rng.choice(candidates)
        end = start + rng.randint(20, 40)
        ready[pos] = end
        schedule.append({"위치": list(pos), "발생틱": start, "복구틱": end})
    return schedule


def request_manual(state, pos, broken):
    """관찰 모드에서만 다음 틱에 반영한다. 같은 칸은 마지막 입력이 유효하다."""
    if state["scheduled"] or state["finished"]:
        return False
    x, y = pos
    grid = state["grid"]
    if not (0 <= y < len(grid) and 0 <= x < len(grid[y]) and grid[y][x] in state["fault_targets"]):
        return False
    state["_events"].setdefault(state["ticks"] + 1, {})[pos] = (broken, None)
    return True


def apply_events(state):
    tick = state["ticks"]
    changed = False
    events = state["_events"].pop(tick, {})
    # 실제 고장 시작 틱을 기준으로 계산하므로 조기 수리 후 재고장도 독립적으로 처리한다.
    if not state["scheduled"]:
        for pos, fault in state["faults"].items():
            if tick - fault["start"] >= AUTO_REPAIR_TICKS:
                events[pos] = (False, None)
    for pos, (broken, estimate) in events.items():
        if broken == (pos in state["faults"]):
            continue
        changed = True
        if broken:
            state["faults"][pos] = {"start": tick, "estimate": estimate}
        else:
            del state["faults"][pos]
        machine = next((m for m in state["machines"] if m["position"] == pos), None)
        if machine and broken and machine["remaining"] > 1:
            # 남은 시간이 1이면 이번 틱에 완료되므로 초기화하지 않는다.
            machine["remaining"] = machine["duration"]
            machine["interrupted"] = True
        state["fault_log"].append({
            "틱": tick, "사건": "고장" if broken else "복구",
            "대상": machine["step"] if machine else "레일", "열": pos[0], "행": pos[1],
            "예상최소틱": estimate[0] if estimate else "",
            "예상최대틱": estimate[1] if estimate else "",
            "작업캐리어": machine["carrier_id"] if machine else None,
        })
    return changed


def save_log(state):
    if not state["fault_log"]:
        return None
    folder = Path(__file__).resolve().parent / "report" / "faults"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / datetime.now().strftime("events_%Y%m%d_%H%M%S_%f.csv")
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(state["fault_log"][0]))
        writer.writeheader()
        writer.writerows(state["fault_log"])
    return path
