from collections import deque

from config import (
    GRID_COLS,
    GRID_ROWS,
    EMPTY,
    CONVEYOR,
    MOVE_INTERVAL
)
from scenario import read_scenario, read_layout, load_scenario
import controller
import faults


def observation(state):
    """제어기에는 현재 상태와 지난 사건만 전달한다."""
    return {key: value for key, value in state.items() if key != "_events"}


def update_heading(state):
    """AI와 대기열 규칙이 참고하도록 지금 어느 캐리어가 어느 설비로 가는지 한 틱에 한 번 기록한다."""
    visible = observation(state)
    state["heading"] = {
        carrier["id"]: controller.choose_process_access(visible, carrier, state["policy"])
        for carrier in state["carriers"]
        if 0 < carrier["stage"] < len(state["recipe"]) and carrier["position"] in state["connections"]
    }


def refresh_routes(state):
    if not state["lines"]:
        return
    # 설비 고장은 레일 거리를 바꾸지 않으므로 막힌 레일이 달라졌을 때만 다시 계산한다.
    blocked = {cell for cell in state["faults"] if cell in state["connections"]}
    if "distances" not in state or blocked != state["blocked_rails"]:
        goals = {cell for group in state["stage_goals"] for cell in group}
        state["distances"] = controller.build_distances(state["connections"], goals, blocked)
        state["blocked_rails"] = blocked
    visible = observation(state)
    for carrier in state["carriers"]:
        if carrier["stage"] == 0 and carrier["position"] in state["connections"]:
            carrier["dough_access"] = controller.choose_dough_access(visible, carrier)


# 빈 격자 생성
def create_grid(rows=GRID_ROWS):

    return [
        [EMPTY for col in range(GRID_COLS)]
        for row in range(rows)
    ]


# 시험용 시설 배치
def create_test_layout(grid):

    for col in range(4, 16):
        grid[7][col] = CONVEYOR
        grid[8][col] = CONVEYOR


# 컨베이어 연결 정보 생성
def create_connections():

    connections = {}

    for col in range(4, 15):
        connections[(col, 7)] = [(col + 1, 7)]

    for col in range(5, 16):
        connections[(col, 8)] = [(col - 1, 8)]

    connections[(15, 7)] = [(15, 8)]
    connections[(4, 8)] = [(4, 7)]

    return connections


def create_line_network(grid, lines, horizontal=False, crossover=None):
    """세로 통로를 기준으로 연결하고 가로 배치에서는 좌표를 서로 바꾼다."""
    connections = {}
    length = GRID_COLS if horizontal else len(grid)

    def connect(start, end):
        if horizontal:
            start = (start[1], start[0])
            end = (end[1], end[0])
        x, y = start
        grid[y][x] = CONVEYOR
        connections.setdefault(start, []).append(end)

    # 양 끝의 공용 통로에서만 다른 통로로 이동할 수 있다.
    left, right = lines[0] - 1, lines[-1] + 2
    for y in (1, length - 3):
        for x in range(left, right):
            connect((x, y), (x + 1, y))
            connect((x + 1, y + 1), (x, y + 1))
        connect((right, y), (right, y + 1))
        connect((left, y + 1), (left, y))

    for x in lines:
        for y in range(1, length - 2):
            connect((x, y), (x, y + 1))
            connect((x + 1, y + 1), (x + 1, y))
    if crossover is not None:
        if not horizontal or not isinstance(crossover, dict):
            raise ValueError("중앙교차로는 가로라인에서 하행열과 상행열로 지정하세요.")
        down, up = crossover.get("하행열"), crossover.get("상행열")
        if type(down) is not int or type(up) is not int or not 2 < down < up < GRID_COLS - 3:
            raise ValueError("중앙교차로의 하행열과 상행열은 공용 통로 사이에서 왼쪽부터 지정하세요.")
        # 위 레일은 오른쪽, 아래 레일은 왼쪽으로 진행한다. 횡단도 한 틱을 쓴다.
        for row in lines:
            connections[(down, row)].append((down, row + 1))
            connections[(up, row + 1)].append((up, row))
    return connections


def add_machine_turns(connections, lines, machines):
    """생산 설비 접속점마다 같은 라인의 반대 방향 레일로 건너가는 길을 추가한다."""
    turns = {}
    for machine in machines:
        x, y = machine["access"]
        # 위 레일은 오른쪽, 아래 레일은 왼쪽으로 진행한다.
        opposite = (x, y + 1) if y in lines else (x, y - 1)
        # 양쪽에서 동시에 건너려 하면 서로 비키지 못하므로 한 방향만 허용한다.
        if (x, y) in connections[opposite]:
            raise ValueError(f"설비반대이동: {(x, y)}과 {opposite}이 서로 마주 봅니다. 설비를 다른 열에 두세요.")
        if opposite not in connections[(x, y)]:
            connections[(x, y)].append(opposite)
        turns[(x, y)] = opposite
    return turns


def find_small_loops(connections, lines):
    """라인 안에서 위아래 레일을 건너는 길마다 가장 짧은 순환 구간을 구한다."""
    rows = {row for y in lines for row in (y, y + 1)}
    loops = set()
    for start, neighbors in connections.items():
        for crossing in neighbors:
            if crossing[0] != start[0] or start[1] not in rows or crossing[1] not in rows:
                continue
            previous = {crossing: None}
            queue = deque([crossing])
            while queue and start not in previous:
                cell = queue.popleft()
                for neighbor in connections[cell]:
                    if neighbor not in previous:
                        previous[neighbor] = cell
                        queue.append(neighbor)
            loop, cell = set(), start
            while cell is not None:
                loop.add(cell)
                cell = previous[cell]
            loops.add(frozenset(loop))
    return sorted(loops, key=sorted)


# 초기 시뮬레이션 상태 생성
def create_simulation(path=None):
    return create_from_data(read_scenario(path))


def create_from_data(data, *, allow_rail_faults=False):
    """실험별 설정으로 독립된 시뮬레이션 상태를 만든다."""
    rows = data.get("격자행수", GRID_ROWS)
    if type(rows) is not int or rows < 10:
        raise ValueError("격자행수는 10 이상의 정수여야 합니다.")
    grid = create_grid(rows)
    lines, starts = read_layout(data, rows)
    horizontal = "가로라인" in data
    interline = data.get("공정간라인이동", False)
    if type(interline) is not bool or (interline and not lines):
        raise ValueError("공정간라인이동은 라인 배치에서 true 또는 false로 지정하세요.")
    if lines:
        connections = create_line_network(grid, lines, horizontal, data.get("중앙교차로"))
    else:
        create_test_layout(grid)
        connections = create_connections()
    if any(position not in connections for position in starts):
        raise ValueError("캐리어 시작점은 레일 위에 있어야 합니다.")
    scenario = load_scenario(grid, data)
    reverse = data.get("설비반대이동", False)
    if type(reverse) is not bool or (reverse and not (horizontal and interline)):
        raise ValueError("설비반대이동은 공정간라인이동을 사용하는 가로라인에서 true 또는 false로 지정하세요.")
    turns = add_machine_turns(connections, lines, scenario["machines"]) if reverse else {}
    # 레일의 시작점과 달리 보관소 한 칸은 여러 캐리어가 공유한다.
    for buffer in scenario["buffers"]:
        for _ in range(buffer["initial_count"]):
            starts.append(buffer["position"])
            buffer["carrier_ids"].append(len(starts))
    if not starts:
        raise ValueError("보관소 초기대수 또는 캐리어시작점으로 캐리어를 배치하세요.")

    state = {
        "grid": grid,
        "connections": connections,
        "turns": turns,
        "heading": {},
        "small_loops": find_small_loops(connections, lines) if turns else [],
        "lines": lines,
        "horizontal": horizontal,
        "interline": interline,
        "policy": data.get("설비선택", "nearest"),
        "machine_at": {m["access"]: m for m in scenario["machines"]},
        "carriers": [
            {"id": number, "position": position, "stage": 0, "work_done": False}
            for number, position in enumerate(starts, start=1)
        ],
        **scenario,
        "started": 0,
        "shipped": 0,
        "ticks": 0,
        "finished": False,
        "move_elapsed": 0.0
    }

    faults.initialize(state, data.get("고장일정"), allow_rail_faults=allow_rail_faults)
    if state["policy"] not in ("nearest", "ect", "queue", "ai"):
        raise ValueError("설비선택은 nearest, ect, queue, ai 중 하나로 지정하세요.")
    if state["policy"] != "nearest" and not interline:
        raise ValueError("ECT, 대기열 규칙과 AI는 공정간라인이동을 사용하는 배치에서 지원합니다.")
    if lines:
        # 가로형은 양방향 모두 생산하고 세로형은 하행만 생산한다.
        lanes = [row for y in lines for row in (y, y + 1)] if horizontal else lines
        axis = 1 if horizontal else 0
        length = GRID_COLS if horizontal else rows
        # 공정 간 이동 시에는 공용 통로에도 출고 접속점을 둘 수 있다.
        stations = state["machines"] if interline else state["machines"] + state["outlets"]
        for station in stations:
            access = station["access"]
            if access[axis] not in lanes or not 2 < access[1 - axis] < length - 3:
                raise ValueError(f"접속점 {access}은 생산 라인에 있어야 합니다.")
        if not interline:
            for lane in lanes:
                line = [m for m in state["machines"] if m["access"][axis] == lane]
                exits = [o for o in state["outlets"] if o["access"][axis] == lane]
                if not exits or set(state["recipe"]) - {m["step"] for m in line}:
                    unit = "행" if horizontal else "열"
                    raise ValueError(f"{lane}{unit}에 필요한 생산설비 또는 출고설비가 없습니다.")
        # 마지막 공정까지 끝나면 출고 접속점이 목적지가 된다.
        state["stage_goals"] = [
            [m["access"] for m in state["machines"] if m["step"] == step]
            for step in state["recipe"]
        ]
        state["stage_goals"].append([o["access"] for o in state["outlets"]])
        if interline and not state["outlets"]:
            raise ValueError("공정 간 이동 시험에는 출고설비가 필요합니다.")
        refresh_routes(state)
        if any(len(dist) != len(connections) for dist in state["distances"].values()):
            raise ValueError("일부 레일에서 목적지에 도달할 수 없습니다.")
    return state


def transfer_carrier(state, buffer, carrier_id):
    """접속점에서는 입고, 보관소 내부에서는 반출한다. 한 틱에 한 대만 허용한다."""
    if state["finished"] or state["ticks"] == buffer["last_transfer"]:
        return False
    carrier = next((c for c in state["carriers"] if c["id"] == carrier_id), None)
    if carrier is None:
        return False
    stored = buffer["carrier_ids"]
    access = buffer["access"]
    if access in state["faults"]:
        return False
    if carrier_id in stored:
        if any(c["position"] == access for c in state["carriers"]):
            return False
        stored.remove(carrier_id)
        carrier["position"] = access
        if state["lines"] and carrier["stage"] == 0:
            carrier["dough_access"] = controller.choose_dough_access(observation(state), carrier)
    elif carrier["position"] == access and len(stored) < buffer["capacity"]:
        carrier["position"] = buffer["position"]
        stored.append(carrier_id)
    else:
        return False
    buffer["last_transfer"] = state["ticks"]
    return True


def turn_full_loops(state, waiting, planned):
    """빈칸 없이 서로 앞 칸을 기다리는 순환 구간은 전체를 한 칸씩 돌린다."""
    visible = observation(state)
    at = {carrier["position"]: carrier for carrier in waiting}
    targets = {cell: controller.next_rail_cell(visible, carrier) for cell, carrier in at.items()}
    for start in at:
        path = []
        cell = start
        while cell in at and cell not in path and targets[cell] != cell:
            path.append(cell)
            cell = targets[cell]
        if cell in path and cell not in state["faults"]:
            for member in path[path.index(cell):]:
                planned[at[member]["id"]] = targets[member]


def yielding_carriers(state, carriers):
    """작업을 마친 캐리어가 설비에서 나올 수 있게 할 일이 없는 캐리어는 접속점 앞에서 양보한다."""
    if not state["turns"]:
        return set()
    visible = observation(state)
    exits = {machine["access"] for machine in state["machines"]
             if machine["carrier_id"] is not None and machine["remaining"] == 0}
    return {carrier["id"] for carrier in carriers if controller.has_no_order(visible, carrier)
            and controller.next_rail_cell(visible, carrier) in exits}


def entering_full_loops(state, carriers, planned):
    """이번 이동으로 작은 순환 구간의 마지막 빈칸을 채우는 캐리어를 찾는다."""
    before = {carrier["position"] for carrier in carriers}
    after = {planned.get(carrier["id"], carrier["position"]) for carrier in carriers}
    return {carrier["id"] for loop in state["small_loops"] if loop <= after and not loop <= before
            for carrier in carriers
            if carrier["position"] not in loop and planned.get(carrier["id"]) in loop}


# 다중 캐리어 동시 이동 계획
def plan_moves(state, carriers, held=()):

    visible = observation(state)
    # 현재 점유된 격자
    occupied = {
        carrier["position"]
        for carrier in carriers
    }

    # 이동 승인을 기다리는 캐리어
    pending = list(carriers)

    # 확정된 이동 계획
    planned = {}

    while pending:

        moved = False
        waiting = []

        for carrier in pending:

            current = carrier["position"]

            target = controller.next_rail_cell(visible, carrier)

            # 이동 불가능하면 대기
            if (carrier["id"] in held or target == current or target in occupied or target in state["faults"]
                    or target not in state["connections"][current]):

                waiting.append(carrier)
                continue

            # 이동 계획 저장
            planned[carrier["id"]] = target

            # 예상 점유 상태 갱신
            occupied.remove(current)
            occupied.add(target)

            moved = True

        # 더 이상 이동 가능한 캐리어가 없는 경우
        if not moved:
            if state["small_loops"]:
                turn_full_loops(state, waiting, planned)
            break

        # 대기 캐리어 다시 검사
        pending = waiting

    return planned


def move_carriers(state):

    # 설비 안의 캐리어는 레일을 점유하거나 이동하지 않는다.
    carriers = [
        carrier for carrier in state["carriers"]
        if carrier["position"] in state["connections"]
    ]
    held = yielding_carriers(state, carriers)
    planned = plan_moves(state, carriers, held)
    # 짧은 순환 구간이 가득 차지 않도록 들어가는 캐리어를 한 대씩 세우고 다시 계획한다.
    # 여러 대 중에서는 세웠을 때 나머지가 가장 많이 움직일 수 있는 캐리어를 고른다.
    # 한 번 세운 캐리어는 다시 고르지 않으므로 반복은 캐리어 수 안에서 끝난다.
    stopped = set()
    while entering := entering_full_loops(state, carriers, planned) - stopped:
        plans = {number: plan_moves(state, carriers, held | {number}) for number in sorted(entering)}
        choice = max(plans, key=lambda number: len(plans[number]))
        held.add(choice)
        stopped.add(choice)
        planned = plans[choice]

    # 모든 이동 계획을 동시에 적용
    for carrier in carriers:

        if carrier["id"] in planned:

            carrier["position"] = planned[carrier["id"]]


def update_machine(state, machine):
    recipe = state["recipe"]
    carriers = state["carriers"]
    at_access = next(
        (c for c in carriers if c["position"] == machine["access"]), None
    )

    broken = machine["position"] in state["faults"]
    access_blocked = machine["access"] in state["faults"]
    if machine["carrier_id"] is None:
        if broken or access_blocked:
            return
        if (at_access is not None and not at_access["work_done"]
                and recipe[at_access["stage"]] == machine["step"]):
            # 혼잡으로 재순환하는 동안 반대편 레일의 공정에 진입하지 않는다.
            if (state["horizontal"] and not state["interline"]
                    and at_access["dough_access"][1] != machine["access"][1]):
                return
            # 첫 설비에 진입할 때 주문 한 건을 확보해 초과 생산을 막는다.
            if at_access["stage"] == 0:
                if state["lines"] and at_access["dough_access"] != machine["access"]:
                    return
                if not at_access.pop("retry_first", False):
                    if state["target"] is not None and state["started"] >= state["target"]:
                        return
                    state["started"] += 1
            if machine["duration"] == 0:
                # 도우는 접속점 도착과 동시에 올리고 레일 점유를 유지한다.
                at_access["stage"] += 1
                at_access["work_done"] = at_access["stage"] == len(recipe)
                return
            at_access["position"] = machine["position"]
            machine["carrier_id"] = at_access["id"]
            machine["remaining"] = machine["duration"]
        return

    # 진입한 다음 이동 주기부터 작업 시간을 차감한다.
    finished = next(c for c in carriers if c["id"] == machine["carrier_id"])
    if machine.get("interrupted"):
        if not broken:
            # 복구 틱에 재시작하고 다음 틱부터 작업 시간을 차감한다.
            machine["interrupted"] = False
        elif (not access_blocked and at_access is None
              and controller.release_interrupted(observation(state), machine, finished)):
            finished["position"] = machine["access"]
            if finished["stage"] == 0:
                finished["retry_first"] = True
                finished["dough_access"] = controller.choose_dough_access(observation(state), finished)
            machine.update(carrier_id=None, remaining=0, interrupted=False)
        return
    if machine["remaining"] > 0:
        machine["remaining"] -= 1
        if machine["remaining"] > 0:
            return
        # 완료 순간에만 진행 단계를 올린다. 복귀 대기 중에는 유지한다.
        finished["stage"] += 1
        finished["work_done"] = finished["stage"] == len(recipe)
    # 작업이 끝나도 접속점이 비기 전까지는 설비를 유지한다.
    if at_access is None and not access_blocked:
        finished["position"] = machine["access"]
        machine["carrier_id"] = None
    elif (state["turns"] and not broken and not access_blocked and not at_access["work_done"]
          and at_access["stage"] > 0 and recipe[at_access["stage"]] == machine["step"]):
        # 설비 앞이 계속 붐비면 다음 캐리어와 자리를 맞바꾼다.
        finished["position"] = machine["access"]
        at_access["position"] = machine["position"]
        machine["carrier_id"] = at_access["id"]
        machine["remaining"] = machine["duration"]


def ship_products(state):
    # 완제품만 0틱에 출고한다. 캐리어는 접속점에 그대로 남는다.
    for outlet in state["outlets"]:
        if outlet["access"] in state["faults"]:
            continue
        for carrier in state["carriers"]:
            if carrier["position"] == outlet["access"] and carrier["work_done"]:
                carrier["stage"] = 0
                carrier["work_done"] = False
                outlet["count"] += 1
                state["shipped"] += 1
                if state["lines"]:
                    carrier["dough_access"] = controller.choose_dough_access(observation(state), carrier)
                if state["shipped"] == state["target"]:
                    state["finished"] = True
                    return
                break


# 시뮬레이션 상태 갱신
def update_simulation(state, dt):

    if state["finished"]:
        return
    state["move_elapsed"] += dt

    # 0.2초를 반복해서 더하거나 뺄 때 발생하는 부동소수점 오차를 보정한다.
    while state["move_elapsed"] + 1e-10 >= MOVE_INTERVAL:

        state["ticks"] += 1
        if faults.apply_events(state):
            refresh_routes(state)
        if state["policy"] in ("queue", "ai"):
            update_heading(state)
        move_carriers(state)
        for machine in state["machines"]:
            update_machine(state, machine)
        ship_products(state)
        if state["finished"]:
            state["move_elapsed"] = 0.0
            return
        for buffer in state["buffers"]:
            carrier_id = controller.choose_buffer_carrier(observation(state), buffer)
            if carrier_id is not None:
                transfer_carrier(state, buffer, carrier_id)

        state["move_elapsed"] = max(0.0, state["move_elapsed"] - MOVE_INTERVAL)
