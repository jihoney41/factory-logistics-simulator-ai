"""작은 신경망으로 다음 공정을 맡길 설비를 고른다."""
import json
from pathlib import Path

import numpy as np

MODEL_DIR = Path(__file__).resolve().parent / "models"
STEP1_PATH = MODEL_DIR / "ai_step1.json"  # ECT를 따라 배운 모델
MODEL_PATH = MODEL_DIR / "ai_policy.json"  # 비교 실험에 쓰는 모델
FEATURES = ("이동거리", "잔여작업", "같은설비로가는수", "나보다가까운수", "설비앞혼잡", "남은주문", "고장설비수",
            "다음공정거리", "시작전주문")
_model = None


def features(state, carrier, candidates):
    """후보 설비마다 제어기가 볼 수 있는 숫자 9개를 만든다. 고장 일정과 복구 시점은 쓰지 않는다."""
    position = carrier["position"]
    others = [c for c in state["carriers"]
              if c["id"] != carrier["id"] and c["position"] in state["connections"]]
    left = state["target"] - state["shipped"]
    unstarted = state["target"] - state["started"]
    # 이 작업을 마친 뒤 갈 수 있는 설비 또는 출고 접속점
    following = [goal for goal in state["stage_goals"][carrier["stage"] + 1]
                 if state["machine_at"].get(goal, {}).get("position") not in state["faults"]]
    rows = []
    for goal in candidates:
        distance = state["distances"][goal]
        travel = distance[position]
        same = [c for c in others if state["heading"].get(c["id"]) == goal]
        closer = sum(distance[c["position"]] < travel for c in same)
        near = sum(distance[c["position"]] <= 3 for c in others)
        rows.append((travel / 20, state["machine_at"][goal]["remaining"] / 20, len(same) / 4,
                     closer / 4, near / 4, min(left, 60) / 60, len(state["faults"]) / 4,
                     min((state["distances"][n][goal] for n in following), default=20) / 20,
                     min(unstarted, 60) / 60))
    return np.array(rows)


def scores(model, x):
    """후보마다 점수 하나를 계산한다. 점수가 가장 높은 설비를 고른다."""
    for weight, bias in model[:-1]:
        x = np.maximum(0, x @ weight + bias)
    weight, bias = model[-1]
    return (x @ weight + bias)[..., 0]


def load_model(path=MODEL_PATH):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if tuple(data["입력"]) != FEATURES:
        raise ValueError("모델의 입력 항목이 현재 코드와 다릅니다. 다시 훈련하세요.")
    return [(np.array(layer["가중치"]), np.array(layer["편향"])) for layer in data["층"]]


def save_model(model, path=MODEL_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    layers = [{"가중치": w.round(6).tolist(), "편향": b.round(6).tolist()} for w, b in model]
    path.write_text(json.dumps({"입력": FEATURES, "층": layers}, ensure_ascii=False), encoding="utf-8")


def use_model(model):
    """훈련 중인 모델을 시뮬레이션에 바로 적용한다."""
    global _model
    _model = model


def choose(state, carrier, candidates):
    global _model
    if _model is None:
        _model = load_model()
    if len(candidates) == 1:
        return candidates[0]
    return candidates[int(np.argmax(scores(_model, features(state, carrier, candidates))))]
