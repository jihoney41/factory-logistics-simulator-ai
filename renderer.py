import math
import pygame

from config import (
    CELL_SIZE,
    MOVE_INTERVAL,
    AUTO_REPAIR_TICKS,
    LINE_HEADER,
    LINE_FOOTER,
    EMPTY,
    CONVEYOR,
    MACHINE,
    BUFFER,
    OUTLET,
    PROCESS_COLORS,
    DEFAULT_PROCESS_COLOR
)

# 시설별 색상
CELL_COLORS = {
    EMPTY: (242, 245, 248),
    CONVEYOR: (160, 172, 185),
    MACHINE: (84, 123, 154),
    BUFFER: (149, 128, 183),
    OUTLET: (25, 129, 104)
}


# 방향 화살표 그리기
def draw_direction_arrow(screen, current, target, junction=False):

    dx = target[0] - current[0]
    dy = target[1] - current[1]

    cx = current[0] * CELL_SIZE + CELL_SIZE // 2
    cy = current[1] * CELL_SIZE + CELL_SIZE // 2

    # 교차점에서는 중심에서 출발해 각 출구만 가리킨다.
    start = (cx, cy) if junction else (cx - dx * 10, cy - dy * 10)
    length = 14 if junction else 10
    end = (cx + dx * length, cy + dy * length)

    arrow_color = (50, 90, 120)

    pygame.draw.line(
        screen, arrow_color, start, end, 2
    )

    head1 = (
        end[0] - dx * 6 + dy * 4,
        end[1] - dy * 6 - dx * 4
    )

    head2 = (
        end[0] - dx * 6 - dy * 4,
        end[1] - dy * 6 + dx * 4
    )

    pygame.draw.line(
        screen, arrow_color, end, head1, 2
    )

    pygame.draw.line(
        screen, arrow_color, end, head2, 2
    )


def draw_carrier(screen, position, stage, recipe, product=None):
    col, row = position
    rect = pygame.Rect(col * CELL_SIZE, row * CELL_SIZE, CELL_SIZE, CELL_SIZE)
    tray = rect.inflate(-8, -8)
    outline = (38, 51, 65)
    frame = (67, 173, 121) if stage == len(recipe) else (223, 179, 78)
    pygame.draw.rect(screen, outline, tray, border_radius=6)
    pygame.draw.rect(screen, frame, tray.inflate(-2, -2), border_radius=5)
    pygame.draw.rect(screen, outline, tray.inflate(-8, -8), border_radius=4)
    if stage == 0:
        return  # 첫 공정 완료 전에는 빈 트레이만 표시
    draw_progress_disc(screen, tray.center, stage, recipe, product)


def draw_progress_disc(screen, center, stage, recipe, product):
    # 도우는 원판 자체다. 그 다음 공정부터 한 조각씩 채운다.
    base = (210, 218, 225)
    if product == "피자":
        base = PROCESS_COLORS["도우"]
        recipe = recipe[1:]
        stage -= 1
    outline = (38, 51, 65)
    radius = CELL_SIZE // 2 - 9
    pygame.draw.circle(screen, outline, center, radius + 1)
    pygame.draw.circle(screen, base, center, radius)
    if not recipe:
        return

    # 12시 방향부터 시계 방향으로 공정 수만큼 원을 나눈다.
    cx, cy = center
    angle = math.tau / len(recipe)

    def edge_point(index):
        return (cx + round(radius * math.sin(index * angle)),
                cy - round(radius * math.cos(index * angle)))

    segments = max(2, math.ceil(48 / len(recipe)))
    for index, step in enumerate(recipe[:stage]):
        arc = [edge_point(index + i / segments) for i in range(segments + 1)]
        color = PROCESS_COLORS.get(step, DEFAULT_PROCESS_COLOR)
        pygame.draw.polygon(screen, color, [center, *arc])

    if len(recipe) > 1:
        for index in range(len(recipe)):
            pygame.draw.line(screen, outline, center, edge_point(index))


def draw_machine_progress(screen, machine):
    if machine["carrier_id"] is None:
        return
    col, row = machine["position"]
    x, y = col * CELL_SIZE, row * CELL_SIZE
    y += CELL_SIZE - 4 if machine["access"][1] < row else 0
    progress = 1 - machine["remaining"] / machine["duration"]
    pygame.draw.rect(screen, (50, 90, 120), (x, y, CELL_SIZE, 4))
    color = (245, 140, 45) if progress == 1 else (67, 173, 121)
    pygame.draw.rect(screen, color, (x, y, int(CELL_SIZE * progress), 4))


def draw_production_info(screen, state, font, title_font):
    """출고 시험의 진행 상황과 캐리어별 공정을 표시한다."""
    ink = (30, 48, 65)
    green = (25, 129, 104)
    white = (255, 255, 255)
    center = screen.get_width() // 2
    vertical = bool(state["lines"]) and not state["horizontal"]
    top = LINE_HEADER if state["lines"] else 0

    def label(text, x, y, color=ink, face=font):
        surface = face.render(text, True, color)
        screen.blit(surface, surface.get_rect(center=(x, y)))

    stored_at = {}
    for number, buffer in enumerate(state["buffers"], 1):
        col, row = buffer["position"]
        x, y = col * CELL_SIZE, row * CELL_SIZE + top
        ids = buffer["carrier_ids"]
        slot = CELL_SIZE // 2
        for i in range(buffer["capacity"]):
            rect = pygame.Rect(x + (i % 2) * slot, y + (i // 2) * slot, slot, slot)
            occupied = i < len(ids)
            color = ink if occupied else (212, 204, 233)
            pygame.draw.rect(screen, color, rect.inflate(-3, -3), border_radius=4)
            if occupied:
                stored_at[ids[i]] = number
                label(str(ids[i]), *rect.center, white)
        if state["horizontal"]:
            direction = 1 if col > buffer["access"][0] else -1
            text = f'보관소 {number}   {len(ids)}/{buffer["capacity"]}'
            cx = x + CELL_SIZE // 2 + 82 * direction
            cy = y + CELL_SIZE // 2
            pygame.draw.rect(screen, (235, 230, 248), (cx - 56, cy - 15, 112, 30), border_radius=7)
            label(text, cx, cy, (85, 56, 139))

    if state["target"] is None:
        return

    def station_label(station, text, color=ink):
        col, row = station["position"]
        offset = 1 if row > station["access"][1] else -1
        x = (col + 0.5) * CELL_SIZE
        y = (row + 0.5) * CELL_SIZE + top
        if vertical:
            x -= 58
        elif state["horizontal"] and len(state["lines"]) > 2 and "step" in station:
            # 설비 두 줄이 맞닿은 구간에서는 레일 진행 방향으로 이름을 붙인다.
            x -= offset * 59
        else:
            y += offset * 42
        surface = font.render(text, True, color, CELL_COLORS[EMPTY])
        bounds = surface.get_rect(center=(x, y))
        screen.blit(surface, bounds.clamp(screen.get_rect()))

    if state["lines"]:
        pygame.draw.rect(screen, ink, (0, 0, screen.get_width(), top + CELL_SIZE))
        footer = LINE_FOOTER + CELL_SIZE
        pygame.draw.rect(screen, CELL_COLORS[EMPTY], (0, screen.get_height() - footer, screen.get_width(), footer))
    else:
        pygame.draw.rect(screen, ink, (center - 320, 40, 640, 80), border_radius=12)
    header_y = 37 if state["lines"] else 78
    status = "출고 완료" if state["finished"] else "생산 중"
    label(f'{state["product"]}  {status}', center - 210, header_y, white, title_font)
    label(f'출고   {state["shipped"]} / {state["target"]}', center, header_y, (126, 232, 185), title_font)
    label(f'{state["ticks"]}틱   /   {state["ticks"] * MOVE_INTERVAL:.1f}초', center + 205, header_y, white)

    busy = {}
    for machine in state["machines"]:
        station_label(machine, machine["step"])
        if state["interline"] and machine["carrier_id"] is None:
            col, row = machine["position"]
            point = (col * CELL_SIZE + CELL_SIZE // 2, row * CELL_SIZE + CELL_SIZE // 2 + top)
            color = PROCESS_COLORS.get(machine["step"], DEFAULT_PROCESS_COLOR)
            pygame.draw.circle(screen, color, point, 12)
            if state["recipe"].count(machine["step"]) == 1:
                number = state["recipe"].index(machine["step"]) + 1
                label(str(number), *point, ink if sum(color) > 450 else white)
        elif machine["duration"] == 0:
            col, row = machine["position"]
            point = (col * CELL_SIZE + CELL_SIZE // 2, row * CELL_SIZE + CELL_SIZE // 2 + top)
            pygame.draw.circle(screen, PROCESS_COLORS["도우"], point, 11)
        if machine["carrier_id"] is not None:
            busy[machine["carrier_id"]] = machine
    for outlet in state["outlets"]:
        col, row = outlet["position"]
        edge = col in (0, len(state["grid"][0]) - 1)
        station_label(outlet, "출고" if edge else f'출고 {outlet["count"]}', green)
        label(str(outlet["count"]) if edge else "OUT",
              (col + 0.5) * CELL_SIZE, (row + 0.5) * CELL_SIZE + top, white)

    # 아래쪽에서 같은 캐리어의 상태를 계속 추적할 수 있도록 ID 순서로 표시한다.
    count = len(state["carriers"])
    spacing = min(160, screen.get_width() // count)
    card_y = screen.get_height() - footer + 12 if state["lines"] else 480
    for index, carrier in enumerate(state["carriers"]):
        col, row = carrier["position"]
        badge = (col * CELL_SIZE + 7, row * CELL_SIZE + 8 + top)
        if carrier["id"] not in stored_at:
            pygame.draw.circle(screen, ink, badge, 8)
            label(str(carrier["id"]), *badge, white)
        stage = carrier["stage"]
        machine = busy.get(carrier["id"])
        if carrier["id"] in stored_at:
            detail = f'보관소 {stored_at[carrier["id"]]} 대기'
        elif machine:
            if machine.get("interrupted"):
                suffix = " 중단"
            else:
                suffix = " 작업 중" if machine["remaining"] else " 복귀 대기"
            detail = machine["step"] + suffix
        elif carrier["work_done"]:
            detail = "출고 대기"
        elif stage:
            detail = state["recipe"][stage - 1] + " 완료"
        else:
            detail = "빈 캐리어"
        x = center + (2 * index + 1 - count) * spacing // 2
        pygame.draw.rect(screen, white, (x - spacing // 2 + 4, card_y, spacing - 8, 80), border_radius=10)
        label(f'#{carrier["id"]}', x - min(42, spacing // 3), card_y + 23, ink)
        if stage and spacing >= 90:  # 카드가 좁으면 번호와 진행 수만 표시한다.
            draw_progress_disc(screen, (x - 5, card_y + 23), stage, state["recipe"], state["product"])
        total = len(state["recipe"])
        if state["product"] == "피자" and total > 1:
            stage = max(0, stage - 1)
            total -= 1
        label(f'{stage}/{total}', x + min(32, spacing // 4), card_y + 23, green)
        if font.size(detail)[0] > spacing - 10 and " " in detail:
            first, second = detail.split(" ", 1)
            label(first, x, card_y + 43)
            label(second, x, card_y + 64)
        else:
            label(detail, x, card_y + 54)


def draw_faults(screen, grid_screen, state, font, paused):
    """캐리어가 있어도 고장 위치와 종류를 확인할 수 있도록 마지막에 그린다."""
    rail_count = 0
    for x, y in state["faults"]:
        rail = state["grid"][y][x] == CONVEYOR
        rail_count += int(rail)
        color = (192, 39, 43) if rail else (140, 29, 100)
        rect = pygame.Rect(x * CELL_SIZE, y * CELL_SIZE, CELL_SIZE, CELL_SIZE)
        pygame.draw.rect(grid_screen, color, rect, 4)
        badge = pygame.Rect(rect.right - 18, rect.top, 18, 18)
        pygame.draw.rect(grid_screen, color, badge)
        cross = badge.inflate(-7, -7)
        pygame.draw.line(grid_screen, (255, 255, 255), cross.topleft, cross.bottomright, 3)
        pygame.draw.line(grid_screen, (255, 255, 255), cross.topright, cross.bottomleft, 3)

    mode = ("설비 고장 일정 · 수동 조작 잠금" if state["scheduled"]
            else f"설비 좌클릭 고장 · 우클릭 복구 · {AUTO_REPAIR_TICKS}틱 자동 복구")
    machine_count = len(state["faults"]) - rail_count
    control = "일시정지 중 · 마침표 한 틱 · Space 재개" if paused else "Space 일시정지"
    total = (len(state["fault_log"]) + len(state["faults"])) // 2
    active = f"설비 고장 {machine_count}대"
    if rail_count:
        active += f" · 레일 {rail_count}칸"
    text = f"{mode}   |   {active}   |   누적 {total}건   |   {control}"
    if not state["scheduled"] and state["_events"]:
        text += "   ·   다음 틱 반영"
    y = 62 if state["lines"] else (108 if state["target"] is not None else 18)
    bar = pygame.Rect(0, 0, 628, 21)
    bar.center = (screen.get_width() // 2, y)
    pygame.draw.rect(screen, (30, 48, 65), bar)
    surface = font.render(text, True, (255, 223, 160) if state["faults"] else (202, 222, 232))
    screen.blit(surface, surface.get_rect(center=bar.center))


# 전체 격자 그리기
def draw_grid(screen, grid, connections):

    for row in range(len(grid)):
        for col in range(len(grid[row])):

            x = col * CELL_SIZE
            y = row * CELL_SIZE

            cell_type = grid[row][col]
            color = CELL_COLORS[cell_type]
            targets = connections.get((col, row), [])
            if (cell_type == CONVEYOR and len(targets) > 1
                    and 2 < col < len(grid[row]) - 3 and 2 < row < len(grid) - 3):
                color = (103, 218, 194)

            rect = pygame.Rect(
                x, y, CELL_SIZE, CELL_SIZE
            )

            pygame.draw.rect(screen, color, rect)

            pygame.draw.rect(
                screen, (222, 228, 234) if cell_type == EMPTY else (180, 180, 180), rect, 1
            )

            if cell_type == CONVEYOR:

                current = (col, row)

                for target in targets:
                    draw_direction_arrow(
                        screen, current, target, len(targets) > 1
                    )
