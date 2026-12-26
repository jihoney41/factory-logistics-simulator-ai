import argparse
import random
import pygame
import faults
from scenario import read_scenario

from config import WIDTH, CELL_SIZE, LINE_HEADER, LINE_FOOTER, BUFFER, MOVE_INTERVAL

from renderer import draw_grid, draw_carrier, draw_machine_progress, draw_production_info, draw_faults

from simulation import (
    create_from_data,
    update_simulation
)


def main():

    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", nargs="?", help="실험 설정 JSON 파일")
    parser.add_argument("--faults", help="고장일정이 포함된 실험용 JSON 파일")
    parser.add_argument("--policy", choices=("nearest", "ect", "queue", "ai"), help="설비 선택 방식")
    parser.add_argument("--random-faults", type=int, metavar="건수",
                        help="생산 설비를 무작위로 고장 냅니다. 제어기는 고장 난 순간에야 압니다")
    parser.add_argument("--seed", type=int, help="같은 무작위 고장을 다시 볼 때 쓰는 번호")
    args = parser.parse_args()
    if args.random_faults is not None and (args.faults or args.random_faults < 1):
        parser.error("--random-faults는 1 이상으로 지정하고 --faults와 함께 쓰지 마세요.")
    try:
        data = read_scenario(args.scenario)
        if args.faults:
            schedule = read_scenario(args.faults).get("고장일정")
            if not isinstance(schedule, list):
                raise ValueError("고장일정 배열을 확인하세요.")
            data["고장일정"] = schedule
        if args.policy:
            data["설비선택"] = args.policy
        if args.random_faults is not None:
            seed = args.seed if args.seed is not None else random.randrange(10_000)
            print(f"무작위 고장 번호: {seed} (같은 고장을 다시 보려면 --seed {seed})")
            positions = [tuple(m["위치"]) for m in data["생산설비"]]
            data["고장일정"] = faults.random_schedule(
                positions, args.random_faults, 12 * data.get("목표수량", 20), seed)
        state = create_from_data(data)
    except (OSError, ValueError) as error:
        parser.error(f"실험 설정 오류: {error}")

    pygame.init()

    top = LINE_HEADER if state["lines"] else 0
    bottom = LINE_FOOTER if state["lines"] else 0
    grid_height = len(state["grid"]) * CELL_SIZE
    height = grid_height + top + bottom
    # 세로로 긴 배치에서는 창이 바탕화면을 벗어나지 않도록 전체 화면을 축소한다.
    desktop_w, desktop_h = pygame.display.get_desktop_sizes()[0]
    scale = min(1, (desktop_w - 40) / WIDTH, (desktop_h - 90) / height)
    window = pygame.display.set_mode((int(WIDTH * scale), int(height * scale)))
    screen = window if scale == 1 else pygame.Surface((WIDTH, height))
    grid_screen = screen.subsurface((0, top, WIDTH, grid_height))

    pygame.display.set_caption("Logistics Simulation")

    clock = pygame.time.Clock()
    font = pygame.font.SysFont("malgungothic", 15)
    title_font = pygame.font.SysFont("malgungothic", 21, bold=True)
    info_font = pygame.font.SysFont("malgungothic", 13)

    running = True
    paused = False

    while running:

        dt = clock.tick(60) / 1000.0
        step = False

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE:
                paused = not paused
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_PERIOD and paused:
                step = True
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 3):
                x = event.pos[0] * WIDTH // window.get_width()
                y = event.pos[1] * height // window.get_height() - top
                faults.request_manual(state, (x // CELL_SIZE, y // CELL_SIZE), event.button == 1)

        # 시뮬레이션 실행
        if not paused or step:
            update_simulation(state, MOVE_INTERVAL if paused else dt)

        # 격자 그리기
        draw_grid(
            grid_screen,
            state["grid"],
            state["connections"]
        )

        # 전체 캐리어 그리기
        for carrier in state["carriers"]:

            col, row = carrier["position"]
            if state["grid"][row][col] == BUFFER:
                continue  # 보관 중이면 보관소 내부의 2×2 구획에 표시한다.
            draw_carrier(
                grid_screen,
                carrier["position"],
                carrier["stage"],
                state["recipe"],
                state["product"]
            )

        for machine in state["machines"]:
            draw_machine_progress(grid_screen, machine)
        draw_production_info(screen, state, font, title_font)
        draw_faults(screen, grid_screen, state, info_font, paused)
        if screen is not window:
            pygame.transform.smoothscale(screen, window.get_size(), window)
        pygame.display.flip()

    pygame.quit()
    path = faults.save_log(state)
    if path:
        print(f"고장·복구 기록 저장: {path}")


if __name__ == "__main__":
    main()
