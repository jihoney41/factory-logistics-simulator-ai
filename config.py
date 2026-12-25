# 격자 공간 설정
GRID_COLS = 20
GRID_ROWS = 15
CELL_SIZE = 40

# 화면 크기
WIDTH = GRID_COLS * CELL_SIZE
HEIGHT = GRID_ROWS * CELL_SIZE
LINE_HEADER = 36
LINE_FOOTER = 64

# 시설 유형
EMPTY = 0
CONVEYOR = 1
MACHINE = 2
BUFFER = 3
OUTLET = 4
BUFFER_CAPACITY = 4

# 초당 시뮬레이션 틱 수와 한 틱의 길이(초)
TICKS_PER_SECOND = 5
MOVE_INTERVAL = 1 / TICKS_PER_SECOND
AUTO_REPAIR_TICKS = 30

# 기본 실험 설정 파일
DEFAULT_SCENARIO = "pizza_crossovers.json"

# 공정별 표시 색상 (빨강, 초록, 파랑)
PROCESS_COLORS = {
    "도우": (255, 234, 197),
    "소스": (228, 65, 54),
    "페퍼로니": (151, 61, 128),
    "굽기": (221, 128, 44),
    "빵": (235, 146, 60),
    "패티": (139, 74, 49),
    "치즈": (255, 223, 68),
}
DEFAULT_PROCESS_COLOR = (80, 184, 222)
