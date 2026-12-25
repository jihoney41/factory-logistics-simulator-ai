import json
from pathlib import Path

from config import (
    DEFAULT_SCENARIO, GRID_COLS, GRID_ROWS, CONVEYOR, EMPTY, MACHINE, BUFFER, OUTLET,
    BUFFER_CAPACITY
)

SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"


def coordinate(value, label, rows=GRID_ROWS):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(n) is not int for n in value)):
        raise ValueError(f"{label} 좌표는 [열, 행] 정수 두 개로 입력하세요.")
    x, y = value
    if not (0 <= x < GRID_COLS and 0 <= y < rows):
        raise ValueError(f"{label} {value}은 격자 밖입니다.")
    return x, y


def read_scenario(path=None):
    path = Path(path) if path is not None else SCENARIO_DIR / DEFAULT_SCENARIO
    # 기존 실행 명령과 사용자 정의 파일 경로를 모두 지원한다.
    if path.parent == Path(".") and not path.exists():
        path = SCENARIO_DIR / path
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("설정 전체를 중괄호로 감싸세요.")
    return data


def read_layout(data, rows=GRID_ROWS):
    if "가로라인" in data and "세로라인" in data:
        raise ValueError("가로라인 또는 세로라인 중 하나만 지정하세요.")
    if "가로라인" not in data and "세로라인" not in data:
        return [], [(4, 7), (5, 7), (12, 7), (15, 8)]
    horizontal = "가로라인" in data
    key = "가로라인" if horizontal else "세로라인"
    lines = data[key]
    low, high, gap = (3, rows - 5, 4) if horizontal else (1, GRID_COLS - 3, 3)
    if (not isinstance(lines, list) or not lines
            or any(type(n) is not int or not low <= n <= high for n in lines)
            or any(b - a < gap for a, b in zip(lines, lines[1:]))):
        raise ValueError(f"{key}은 {low}~{high} 범위에서 {gap}칸 이상 간격으로 오름차순 지정하세요.")
    starts = data.get("캐리어시작점", [])
    if not isinstance(starts, list):
        raise ValueError("캐리어시작점에 레일 좌표를 입력하세요.")
    positions = [coordinate(point, "캐리어시작점", rows) for point in starts]
    if len(set(positions)) != len(positions):
        raise ValueError("캐리어 시작점이 겹칩니다.")
    return lines, positions


def load_scenario(grid, data):
    recipe = data.get("레시피")
    if (not isinstance(recipe, list) or not recipe
            or any(not isinstance(step, str) or not step.strip() for step in recipe)):
        raise ValueError("레시피에 공정 이름을 한 개 이상 입력하세요.")
    default_ticks = data.get("작업틱")
    if "작업틱" in data and (type(default_ticks) is not int or default_ticks < 1):
        raise ValueError("공통 작업틱은 1 이상의 정수여야 합니다.")

    machines = []
    outlets = []
    buffers = []
    accesses = set()
    for kind, cell in [("생산설비", MACHINE), ("보관소", BUFFER), ("출고설비", OUTLET)]:
        facilities = data.get(kind, [])
        if not isinstance(facilities, list):
            raise ValueError(f"{kind} 항목은 배열이어야 합니다.")
        for number, item in enumerate(facilities, 1):
            label = f"{kind} {number}번"
            if not isinstance(item, dict):
                raise ValueError(f"{label} 설정을 확인하세요.")
            x, y = coordinate(item.get("위치"), label, len(grid))
            ax, ay = coordinate(item.get("접속점"), label + " 접속점", len(grid))
            if grid[y][x] != EMPTY:
                raise ValueError(f"{label} 위치 {(x, y)}가 다른 시설과 겹칩니다.")
            if grid[ay][ax] != CONVEYOR or abs(x-ax) + abs(y-ay) != 1:
                raise ValueError(f"{label} 접속점은 상하좌우로 인접한 레일이어야 합니다.")
            if (ax, ay) in accesses:
                raise ValueError(f"{label} 접속점 {(ax, ay)}을 이미 사용 중입니다.")
            accesses.add((ax, ay))
            grid[y][x] = cell
            if cell == BUFFER:
                count = item.get("초기대수", 0)
                if type(count) is not int or not 0 <= count <= BUFFER_CAPACITY:
                    raise ValueError(f"{label} 초기대수는 0~{BUFFER_CAPACITY} 사이의 정수여야 합니다.")
                buffers.append({
                    "position": (x, y), "access": (ax, ay),
                    "capacity": BUFFER_CAPACITY, "initial_count": count,
                    "carrier_ids": [], "last_transfer": -1
                })
            if cell == OUTLET:
                if item.get("작업틱", 0) != 0:
                    raise ValueError(f"{label} 출고는 접속점에서 즉시 처리하므로 0틱입니다.")
                outlets.append({"position": (x, y), "access": (ax, ay), "count": 0})
            if cell == MACHINE:
                step = item.get("공정")
                if not isinstance(step, str) or not step.strip():
                    raise ValueError(f"{label} 공정 이름을 입력하세요.")
                # 도우는 공통 시간에서 제외한다. 기존 파일의 명시적 시간은 유지한다.
                ticks = item.get("작업틱", 0 if step == "도우" else default_ticks)
                if ticks is None:
                    raise ValueError(f"{label}의 작업틱 또는 공통 작업틱을 지정하세요.")
                minimum = 0 if step == "도우" else 1
                if type(ticks) is not int or ticks < minimum:
                    raise ValueError(f"{label} 작업틱은 {minimum} 이상의 정수여야 합니다.")
                machines.append({
                    "step": step, "position": (x, y), "access": (ax, ay),
                    "duration": ticks, "remaining": 0, "carrier_id": None
                })

    missing = set(recipe) - {m["step"] for m in machines}
    if missing:
        raise ValueError("설비가 없는 공정: " + ", ".join(sorted(missing)))
    product = data.get("제품", "제품")
    target = data.get("목표수량")
    if product == "피자" and recipe[0] != "도우":
        raise ValueError("피자의 첫 공정은 도우여야 합니다.")
    # 출고가 없는 기존 단일 작업 시험 파일도 그대로 읽는다.
    if product == "피자" or outlets or "목표수량" in data or "출고설비" in data:
        if type(target) is not int or target < 1:
            raise ValueError("목표수량은 1 이상의 정수여야 합니다.")
        if not outlets:
            raise ValueError("목표수량을 출고할 출고설비가 필요합니다.")
    return {
        "product": product, "recipe": recipe, "machines": machines,
        "outlets": outlets, "buffers": buffers, "target": target
    }
