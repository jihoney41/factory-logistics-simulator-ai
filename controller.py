from collections import deque


def choose_buffer_carrier(state, buffer):
    """기본 정책은 필요한 수만큼 보관 순서대로 레일에 투입한다."""
    if not buffer["carrier_ids"]:
        return None
    if state["target"] is not None:
        stored = sum(len(b["carrier_ids"]) for b in state["buffers"])
        active = len(state["carriers"]) - stored
        if active >= state["target"] - state["shipped"]:
            return None
    return buffer["carrier_ids"][0]


def build_distances(connections, destinations, blocked=()):
    """각 목적지까지 남은 이동 칸 수를 역방향 BFS로 구한다."""
    incoming = {cell: [] for cell in connections}
    for cell, neighbors in connections.items():
        for neighbor in neighbors:
            # 고장 칸에서 나갈 수 있지만 그 칸으로 들어갈 수는 없다.
            if neighbor not in blocked:
                incoming[neighbor].append(cell)

    distances = {}
    for goal in destinations:
        distance = {goal: 0}
        queue = deque([goal])
        while queue:
            cell = queue.popleft()
            for previous in incoming[cell]:
                if previous not in distance:
                    distance[previous] = distance[cell] + 1
                    queue.append(previous)
        distances[goal] = distance
    return distances


def choose_dough_access(state, carrier):
    """기준 제어기. 나중에 AI가 이 선택을 담당할 수 있다."""
    position = carrier["position"]
    distances = state["distances"]
    candidates = reachable_goals(state, position, 0)
    return min(candidates, key=lambda goal: distances[goal][position], default=None)


def reachable_goals(state, position, stage):
    candidates = state["stage_goals"][stage]
    if not state["faults"]:
        return candidates
    return [goal for goal in candidates
            if goal not in state["faults"] and position in state["distances"][goal]
            and state["machine_at"].get(goal, {}).get("position") not in state["faults"]]


def release_interrupted(state, machine, carrier):
    """대체 설비로 갈 수 있으면 반출하고, 없으면 원래 설비에서 복구를 기다린다."""
    return state["interline"] and bool(reachable_goals(state, machine["access"], carrier["stage"]))


def carriers_ahead(state, carrier, goal):
    """같은 설비로 가는 다른 캐리어 중 나보다 먼저 도착할 대수를 센다."""
    distance = state["distances"][goal]
    return sum(distance[other["position"]] < distance[carrier["position"]] for other in state["carriers"]
               if other["id"] != carrier["id"] and state["heading"].get(other["id"]) == goal
               and other["position"] in state["connections"])


def choose_process_access(state, carrier, policy):
    """같은 BFS 거리표에서 최단거리 또는 예상 완료 시간으로 설비를 고른다."""
    position = carrier["position"]
    candidates = reachable_goals(state, position, carrier["stage"])
    if not candidates:
        return None
    distances = state["distances"]
    if policy == "nearest" or carrier["work_done"]:
        return min(candidates, key=lambda goal: distances[goal][position])
    if policy == "ai":
        import ai_policy  # numpy가 없어도 기존 두 방식은 실행할 수 있게 필요할 때만 불러온다.
        return ai_policy.choose(state, carrier, candidates)
    if policy not in ("ect", "queue"):
        raise ValueError(f"지원하지 않는 설비 선택 방식입니다: {policy}")

    def completion_time(goal):
        machine = state["machine_at"][goal]
        travel = distances[goal][position]
        busy = machine["remaining"]
        if policy == "queue":
            # 먼저 도착할 캐리어의 작업 시간까지 더한다.
            busy += machine["duration"] * carriers_ahead(state, carrier, goal)
        # 이동 중에도 기존 작업은 진행된다. 동률이면 가까운 설비를 우선한다.
        return max(travel, busy) + machine["duration"], travel

    return min(candidates, key=completion_time)


def has_no_order(state, carrier):
    """목표만큼 생산을 시작했으면 빈 캐리어가 새로 맡을 주문은 없다."""
    return (carrier["stage"] == 0 and state["target"] is not None
            and state["started"] >= state["target"] and not carrier.get("retry_first"))


def next_rail_cell(state, carrier):
    # 직선 구간은 그대로 이동하고 분기점에서 목적지까지의 거리를 비교한다.
    pos = carrier["position"]
    choices = state["connections"][pos]
    if pos in state["turns"] and has_no_order(state, carrier):
        # 할 일이 없는 캐리어가 설비 앞의 짧은 순환 구간을 맴돌며 길을 막지 않게 한다.
        choices = [cell for cell in choices if cell != state["turns"][pos]]
    if state["faults"]:
        choices = [cell for cell in choices if cell not in state["faults"]]
        if not choices:
            return pos
        if not state["lines"]:
            return choices[0]
    if len(choices) == 1 and not state["faults"]:
        return choices[0]
    goal = carrier["dough_access"]
    if (state["interline"] or state["faults"]) and carrier["stage"] > 0:
        goal = choose_process_access(state, carrier, state["policy"])
    if goal is None:
        return choices[0] if pos in state["faults"] else pos
    distances = state["distances"][goal]
    available = [cell for cell in choices if cell in distances]
    if not available:
        return choices[0] if pos in state["faults"] else pos
    return min(available, key=distances.get)
