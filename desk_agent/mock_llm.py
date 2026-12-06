"""MockLLM — Jetson 없이 에이전트 루프 전체를 시험하기 위한 키워드 규칙 흉내.

진짜 LLM이 아니다. 용도는 두 가지다.
  1) 보드가 없을 때 센서→판정→도구→Guardrails→장치 흐름이 끝까지 도는지 확인
  2) '규칙 기반(if-else)' 기준선: 같은 평가셋에서 파인튜닝 LLM과 비교해 LLM이 필요한 이유를 보인다
"""
import json

from .judge import expected_actions
from .report import describe_actions, describe_inspection, short_alert

ITEM_WORDS = {"book": ["책", "교재", "노트"], "cup": ["컵", "머그", "텀블러"], "bottle": ["병", "물병", "페트"]}
ZONE_WORDS = {"left": ["왼쪽"], "center": ["가운데", "중앙"], "right": ["오른쪽"]}


def _items(text):
    return [i for i, ws in ITEM_WORDS.items() if any(w in text for w in ws)]


def _call(*calls):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"m{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a, ensure_ascii=False)}}
        for i, (n, a) in enumerate(calls)]}


def _say(text):
    return {"role": "assistant", "content": text}


def _first_user(messages):
    return next(m["content"] for m in messages if m["role"] == "user")


def _wants_check(text):
    return any(w in text for w in ("확인", "검사", "다시 봐", "봐줘", "봐 줘", "체크"))


def _plan_user(text):
    if text.startswith("[이벤트]"):
        return _call(("save_baseline", {})) if "자리 비움 버튼" in text else _call(("inspect_desk", {}))
    items = _items(text)
    if items and any(w in text for w in ("옮겨도", "허용", "괜찮", "움직여도")):
        zones = [z for z, ws in ZONE_WORDS.items() if any(w in text for w in ws)]
        args = {"item": items[0], "allowed": True}
        if zones:
            args["zones"] = zones
        return _call(("set_move_permission", args))
    if items and any(w in text for w in ("알려", "취소", "안 돼", "안돼", "옮기면")):
        return _call(("set_move_permission", {"item": items[0], "allowed": False}))
    if "LED" in text.upper() and any(w in text for w in ("꺼", "끄")):
        return _call(("set_led", {"color": "off"}))
    if "깃발" in text and "내려" in text:
        return _call(("set_flag", {"up": False}))
    if any(w in text for w in ("기억", "저장")):
        return _call(("save_baseline", {}))
    if any(w in text for w in ("마지막", "아까", "지난")):
        return _call(("get_last_inspection", {}))
    if _wants_check(text):
        return _call(("inspect_desk", {}))
    return _say("죄송하지만 그 기능은 없어요. 책상 기억, 확인, 이동 허용, 지난 결과 조회를 할 수 있어요.")


def mock_llm(messages, tools):
    last = messages[-1]
    if last["role"] == "user":
        return _plan_user(last["content"]), 0.0, {}
    name = last["name"]
    result = json.loads(last["content"])
    user = _first_user(messages)
    if name == "set_move_permission" and "error" not in result and _wants_check(user):
        return _call(("inspect_desk", {})), 0.0, {}
    if name == "inspect_desk" and "error" not in result:
        if result["status"] != "ok":
            return _say(describe_inspection(result)), 0.0, {}
        shock = "충격" in user
        exp = expected_actions(result, mode=result.get("mode", "present"), shock=shock)
        calls = []
        if exp["led"]:
            calls.append(("set_led", {"color": exp["led"]}))
        if exp["flag"] is not None:
            calls.append(("set_flag", {"up": exp["flag"]}))
        if exp["alert"]:
            calls.append(("send_alert", {"level": exp["alert"], "message": short_alert(result, shock)}))
        return (_call(*calls) if calls else _say(describe_inspection(result))), 0.0, {}
    if name in ("set_led", "set_flag") and not any(m["role"] == "tool" and m["name"] == "inspect_desk"
                                                     for m in messages):
        return _say("LED를 껐어요." if name == "set_led" else "경고 깃발을 내렸어요."), 0.0, {}
    if name in ("set_led", "set_flag", "send_alert"):
        insp = next(json.loads(m["content"]) for m in reversed(messages)
                    if m["role"] == "tool" and m["name"] == "inspect_desk")
        done = {}
        fails = []
        for m in messages:
            if m["role"] == "tool" and m["name"] in ("set_led", "set_flag", "send_alert"):
                r = json.loads(m["content"])
                if "error" in r:
                    fails.append(f"{m['name']} 실패: {r['error']}")
        for m in messages:
            for c in m.get("tool_calls") or []:
                a = json.loads(c["function"]["arguments"])
                done[c["function"]["name"]] = a
        text = describe_inspection(insp) + " " + describe_actions(
            led=done.get("set_led", {}).get("color"), flag=done.get("set_flag", {}).get("up"),
            alert=done.get("send_alert", {}).get("level"), failures=fails)
        return _say(text.strip()), 0.0, {}
    if "error" in result:
        return _say(f"요청을 처리하지 못했어요: {result['error']}"), 0.0, {}
    if name == "save_baseline":
        items = ", ".join(f"{k}={v}" for k, v in result["baseline"].items())
        return _say(f"지금 책상 상태를 기억했어요 ({items})."), 0.0, {}
    if name == "set_move_permission":
        return _say(f"이동 허용 정책을 바꿨어요: {result['permissions']}. 다음 검사부터 적용돼요."), 0.0, {}
    if name == "get_last_inspection":
        return _say(f"마지막 검사({result.get('time')}): {describe_inspection(result)}"), 0.0, {}
    return _say("완료했어요."), 0.0, {}

