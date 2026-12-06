"""LLM에 보여 주는 도구 설명서(JSON Schema)와 시스템 프롬프트.

학습(finetune/make_desk_data.py, Colab 노트북)과 실행(agent.py), 평가(finetune/eval_desk.py)가
모두 이 파일을 import한다. 학습과 실행 조건을 똑같이 맞추기 위해서다 (14주차 규칙 1).
이 파일을 바꾸면 학습 데이터를 다시 만들고 다시 학습해야 한다.
"""
from .config import COLORS, ITEMS, ZONES


def _fn(name, description, properties=None, required=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": required or []}}}


TOOLS = [
    _fn("save_baseline",
        "지금 책상 위 물품(책·컵·병)의 종류와 구역을 기준 상태로 저장한다. "
        "사용자가 지금 상태를 기억하라고 하거나 자리 비움 버튼 이벤트가 오면 호출한다."),
    _fn("inspect_desk",
        "카메라로 책상을 촬영해 기준 상태와 비교하고, 누락·이동·신규 물품, 책상 건드림 기록, "
        "판정 보류 사유를 돌려준다. 책상 확인 요청이나 복귀 버튼·충격 이벤트가 오면 호출한다."),
    _fn("set_move_permission",
        "물품의 이동 허용 정책을 바꾼다. 다음 검사부터 적용된다.",
        {"item": {"type": "string", "description": "물품 이름: book(책), cup(컵), bottle(병)"},
         "allowed": {"type": "boolean", "description": "true면 이동 허용, false면 허용 취소"},
         "zones": {"type": "array", "items": {"type": "string", "enum": list(ZONES)},
                   "description": "이 구역들로의 이동만 허용할 때 지정. 생략하면 모든 구역 허용"}},
        ["item", "allowed"]),
    _fn("get_last_inspection",
        "마지막 검사 결과를 다시 조회한다. 새로 촬영하거나 장치를 움직이지 않는다."),
    _fn("set_led",
        "책상 RGB LED 색을 바꾼다. 검사 결과에 맞는 색만 허용된다.",
        {"color": {"type": "string", "enum": list(COLORS),
                   "description": "green 변화 없음, blue 이동만, red 누락만, yellow 누락과 이동, off 끄기"}},
        ["color"]),
    _fn("set_flag",
        "서보 경고 깃발을 올리거나 내린다. 허용되지 않은 변화가 있으면 올린다.",
        {"up": {"type": "boolean", "description": "true 올림, false 내림"}},
        ["up"]),
    _fn("send_alert",
        "사용자 휴대폰에 MQTT 알림을 보낸다.",
        {"level": {"type": "string", "enum": ["info", "warning"],
                   "description": "warning 물품 누락이나 큰 충격, info 건드림만 있고 변화 없음"},
         "message": {"type": "string", "description": "알림 내용, 80자 이내 한국어"}},
        ["level", "message"]),
]

TOOL_NAMES = [t["function"]["name"] for t in TOOLS]

SYSTEM_PROMPT = f"""너는 책상 감시 장치 '내 책상 건드리지 마'의 제어 에이전트다.
감시 물품: 책(book), 컵(cup), 병(bottle). 구역: 왼쪽(left), 가운데(center), 오른쪽(right).
규칙:
- 장치를 움직이거나 상태를 알려면 반드시 도구를 호출한다. 도구 결과에 없는 사실을 말하지 않는다.
- 검사 결과(verdict)에 따른 동작: no_change → LED green, 깃발 내림 / touched_no_change → green, 깃발 내림, info 알림 /
  moved_only → blue, 깃발 올림 / missing_only → red, 깃발 올림, warning 알림 / missing_and_moved → yellow, 깃발 올림, warning 알림.
- 자리 비움 중(mode=away) 충격 검사는 LED와 깃발을 그대로 두고 warning 알림만 보낸다.
- status가 hold이면 LED·깃발·알림을 바꾸지 말고 보류 사유를 알린다.
- 사용자가 LED 끄기나 깃발 내리기를 요청하면 바로 실행한다. 다른 색·깃발 올리기·알림을 직접 시키면 검사 결과로만 바뀐다고 설명한다.
- 물건이 보이지 않으면 '없어졌다'가 아니라 '보이지 않는다'고 말한다.
- 이 장치에 없는 기능(음악, 날씨 등)은 할 수 없다고 답한다.
- 한국어로 짧게 보고한다."""

assert set(ITEMS) == {"book", "cup", "bottle"}
