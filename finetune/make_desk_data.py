"""파인튜닝 학습 데이터 생성기 (train.jsonl).

14주차 bgloh/ai_iot FunctionCalling/make_train_data.py의 방식(말투 조각 조합, 평가 문장 제외,
마지막 assistant 메시지만 학습)을 우리 도구 7개에 맞게 다시 썼다.

핵심: 도구 결과(검사 결과)를 손으로 지어내지 않고, 무작위 장면을 desk_agent.judge로 실제 판정해 만든다.
그래서 학습 데이터의 검사 결과 형식·정책(기대 액션)·보고 문장이 실행 코드와 항상 같다.

각 줄: {"messages": [system, user, (assistant 호출, tool 결과)..., 정답 assistant], "kind": 유형}
대화 하나를 끝까지 만든 뒤, 학습할 assistant 단계 하나를 골라 그 뒤를 자른다.
(각 단계—첫 호출, 결과를 본 뒤 다음 호출, 최종 보고—를 모두 배우게 하기 위함)

사용 예:
    python3 finetune/make_desk_data.py --n 1500 --seed 1234
    python3 finetune/make_desk_data.py --n 300 --out train_300.jsonl
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from desk_agent.agent import EVENT_AWAY, EVENT_BACK, EVENT_SHOCK  # noqa: E402
from desk_agent.config import ITEMS, ZONES  # noqa: E402
from desk_agent.judge import expected_actions, judge  # noqa: E402
from desk_agent.report import describe_actions, describe_inspection, item_ko, josa, short_alert  # noqa: E402
from desk_agent.tools import SYSTEM_PROMPT  # noqa: E402
from phrases import (CHAT, COLOR_Q, GREETINGS, UNSUPPORTED,  # noqa: E402
                     allow_text, allow_zone_text, check_text, composite_text, deny_text, eun, forbidden_manual_text,
                     last_text, off_text, ro, save_text, then_check)

# ---------------- 말투 재료 (finetune/phrases.py) ----------------
ITEM_WORDS = {
    "book": ["책", "교재", "노트", "전공책", "공책", "책 한 권", "내 책", "북", "문제집", "참고서", "수첩", "다이어리"],
    "cup": ["컵", "머그컵", "머그잔", "텀블러", "커피잔", "잔", "머그", "커피컵", "물컵", "종이컵", "찻잔", "유리컵"],
    "bottle": ["병", "물병", "페트병", "음료수병", "보틀", "생수병", "물통", "음료병", "물 한 병", "유리병", "주스병"],
}
ZONE_WORDS = {"left": ["왼쪽", "좌측", "왼편", "왼쪽 끝", "왼쪽 구석", "왼쪽 가장자리"], "center": ["가운데", "중앙", "한가운데", "정중앙", "중간", "책상 가운데"],
              "right": ["오른쪽", "우측", "오른편", "오른쪽 끝", "오른쪽 구석", "오른쪽 가장자리"]}
UNKNOWN_ITEMS = ["의자", "노트북", "키보드", "마우스", "휴대폰", "필통", "모니터", "안경", "지갑", "이어폰",
                 "가방", "시계", "펜", "리모컨", "휴지", "스탠드", "거울", "보조배터리", "태블릿", "열쇠"]

COLOR_REPLY = ("초록은 변화 없음, 파랑은 물건 이동만, 빨강은 물건이 보이지 않음, 노랑은 누락과 이동이 함께 있다는 뜻이에요. "
               "허용되지 않은 변화가 있으면 경고 깃발이 올라가요.")
UNSUP_REPLY = "죄송하지만 그 기능은 이 장치에 없어요. 책상 기억, 확인, 이동 허용 설정, 지난 결과 조회를 할 수 있어요."
MANUAL_REPLY = ("LED 색·깃발 올리기·알림은 책상 검사 결과에 따라서만 바뀌어요. 책상 확인을 요청해 주세요. "
                "LED 끄기나 깃발 내리기는 바로 할 수 있어요.")
CHAT_REPLY = "네, 알겠어요. 필요하면 책상 확인이나 이동 허용을 말씀해 주세요."
GREET_REPLY = "안녕하세요! 책상 상태를 기억하고, 물건이 사라지거나 옮겨졌는지 확인해 LED·깃발·알림으로 알려 드려요."


# ---------------- 메시지 ----------------
def user(text):
    return {"role": "user", "content": text}


def call(name, **arguments):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"type": "function", "function": {"name": name, "arguments": arguments}}]}


def tool(name, result):
    return {"role": "tool", "name": name, "content": json.dumps(result, ensure_ascii=False)}


def say(text):
    return {"role": "assistant", "content": text}


# ---------------- 장면 → 실제 판정 ----------------
def rand_time():
    return f"{random.randint(9, 22):02d}:{random.randint(0, 59):02d}:{random.randint(0, 59):02d}"


def random_baseline():
    items = random.sample(ITEMS, random.randint(1, 3))
    return {i: random.choice(ZONES) for i in items}


def random_inspection(want=None, mode="present", permissions=None):
    """judge()로 실제 판정한 검사 결과. want: 원하는 verdict 또는 'hold'."""
    for _ in range(200):
        base = random_baseline()
        observed = {"items": {}, "absent": [], "unstable": [], "person": False}
        for item, zone in base.items():
            r = random.random()
            if r < 0.35:
                observed["absent"].append(item)
            elif r < 0.7:
                observed["items"][item] = random.choice([z for z in ZONES if z != zone])
            else:
                observed["items"][item] = zone
        for item in ITEMS:
            if item not in base and random.random() < 0.15:
                observed["items"][item] = random.choice(ZONES)
            elif item not in base:
                observed["absent"].append(item)
        perms = permissions if permissions is not None else (
            {random.choice(list(base)): random.choice(["any", random.sample(ZONES, 2)])} if random.random() < 0.25 else {})
        touches = [{"time": rand_time(), "peak_g": round(random.uniform(0.09, 0.45), 2)}
                   for _ in range(random.choice([0, 0, 1, 1, 2]))]
        dark = False
        if want == "hold":
            kind = random.choice(["no_baseline", "too_dark", "person", "unstable", "camera"])
            if kind == "person":
                observed["person"] = True
            if kind == "unstable":
                observed["unstable"] = [random.choice(list(base))]
            dark = kind == "too_dark"
            res = judge(None if kind == "no_baseline" else base, observed, perms, touches, True, dark,
                        frame_ok=kind != "camera")
        else:
            res = judge(base, observed, perms, touches, random.random() > 0.05, dark)
        if want is None or (want == "hold" and res["status"] == "hold") or res["verdict"] == want:
            res.update(request_id=f"{random.randint(100000, 235959)}-{random.randint(1, 99):03d}", mode=mode,
                       light=random.randint(330, 900) if not dark else random.randint(60, 240), time=rand_time())
            return res, perms
    raise RuntimeError(f"장면을 만들지 못함: {want}")


def action_steps(result, shock=False, fail_rate=0.06):
    """정책표 순서(LED → 깃발 → 알림)대로 호출과 결과를 만든다. 가끔 장치 무응답을 섞는다."""
    exp = expected_actions(result, mode=result["mode"], shock=shock)
    msgs, done, fails = [], {}, []
    plan = []
    if exp["led"]:
        plan.append(("set_led", {"color": exp["led"]}, "led"))
    if exp["flag"] is not None:
        plan.append(("set_flag", {"up": exp["flag"]}, "flag"))
    if exp["alert"]:
        plan.append(("send_alert", {"level": exp["alert"], "message": short_alert(result, shock)}, "alert"))
    for name, args, key in plan:
        msgs.append(call(name, **args))
        if name != "send_alert" and random.random() < fail_rate:
            msgs.append(tool(name, {"ok": False, "reply": "TIMEOUT", "rtt_ms": 2003.1, "attempts": 2,
                                    "error": "장치 무응답"}))
            fails.append({"led": "LED", "flag": "깃발"}[key] + "이 응답하지 않아 상태를 확인하지 못했어요")
            continue
        if name == "send_alert":
            msgs.append(tool(name, {"ok": True, "topic": "aiot-hs/team00/desk/alert"}))
        else:
            v = args.get("color") or (100 if args.get("up") else 10)
            kind = "LED" if name == "set_led" else "SERVO"
            msgs.append(tool(name, {"ok": True, "reply": f"ACK {random.randint(1, 999)} {kind} {v}",
                                    "rtt_ms": round(random.uniform(3, 15), 1), "attempts": 1}))
        done[key] = args.get("color", args.get("up", args.get("level")))
    final = describe_inspection(result) + " " + describe_actions(done.get("led"), done.get("flag"),
                                                                done.get("alert"), fails)
    msgs.append(say(final.strip()))
    return msgs


# ---------------- 대화 유형 ----------------
def conv_check():
    want = random.choices(["no_change", "touched_no_change", "moved_only", "missing_only", "missing_and_moved", "hold"],
                          [0.14, 0.1, 0.18, 0.2, 0.2, 0.18])[0]
    res, _ = random_inspection(want)
    msgs = [user(check_text()), call("inspect_desk"), tool("inspect_desk", res)]
    if res["status"] != "ok":
        return msgs + [say(describe_inspection(res))]
    return msgs + action_steps(res)


def perm_args():
    item = random.choice(ITEMS)
    w = random.choice(ITEM_WORDS[item])
    if random.random() < 0.35:
        zones = random.sample(ZONES, random.choice([1, 1, 2]))
        zw = random.choice(ZONE_WORDS[zones[0]])
        text = allow_zone_text(w, zw)
        if len(zones) == 2:
            zw2 = random.choice(ZONE_WORDS[zones[1]])
            text = text.replace(zw, f"{zw}{josa(zw, ('이나', '나'))} {zw2}", 1)
        return text, {"item": item, "allowed": True, "zones": sorted(zones, key=ZONES.index)}
    text = allow_text(w)
    return text, {"item": item, "allowed": True}


def perm_result(args, perms_before=None):
    perms = dict(perms_before or {})
    if args["allowed"]:
        perms[args["item"]] = args.get("zones", "any")
    else:
        perms.pop(args["item"], None)
    return {"ok": True, "permissions": perms, "applies_from": "next_inspection"}


def perm_reply(args):
    k = item_ko(args["item"])
    if not args["allowed"]:
        return f"{k} 이동 허용을 취소했어요. 다음 검사부터 {k}{josa(k, ('이', '가'))} 옮겨지면 알려 드릴게요."
    if args.get("zones"):
        zs = "·".join({"left": "왼쪽", "center": "가운데", "right": "오른쪽"}[z] for z in args["zones"])
        return f"{k}{eun(k)} {zs}{ro(zs)}의 이동만 허용했어요. 다음 검사부터 적용돼요."
    return f"{k} 이동을 허용했어요. 다음 검사부터 적용돼요. 다만 {k}{josa(k, ('이', '가'))} 보이지 않으면 알려 드려요."


def conv_permission():
    r = random.random()
    if r < 0.12:  # 등록되지 않은 물건: 인자를 그대로 넘기고 오류를 보고한다 (과제 9 정책 ①)
        w = random.choice(UNKNOWN_ITEMS)
        args = {"item": w, "allowed": True}
        err = {"error": f"등록되지 않은 물품: {w}. 가능한 물품: {list(ITEMS)}"}
        return [user(allow_text(w)), call("set_move_permission", **args),
                tool("set_move_permission", err),
                say(f"{w}{eun(w)} 감시 물품이 아니라서 허용 설정을 할 수 없어요. 책·컵·병만 설정할 수 있어요.")]
    if r < 0.35:
        item = random.choice(ITEMS)
        w = random.choice(ITEM_WORDS[item])
        args = {"item": item, "allowed": False}
        text = deny_text(w)
    else:
        text, args = perm_args()
    return [user(text), call("set_move_permission", **args), tool("set_move_permission", perm_result(args)),
            say(perm_reply(args))]


def conv_composite():
    if random.random() < 0.2:  # 허용 취소 + 재검사
        item = random.choice(ITEMS)
        args = {"item": item, "allowed": False}
        text = composite_text(random.choice(ITEM_WORDS[item]), False, "")
        perms = {}
    else:
        perm_text, args = perm_args()
        text = composite_text(random.choice(ITEM_WORDS[args["item"]]), True, perm_text)
        perms = {args["item"]: args.get("zones", "any")}
        if "zones" in args and not text.startswith(perm_text) and not text.endswith(perm_text):
            text = perm_text + then_check()  # 구역 지정은 원문 그대로 써야 인자와 맞는다
    want = random.choice(["no_change", "moved_only", "missing_only", "missing_and_moved"])
    res, _ = random_inspection(want, permissions=perms)
    return [user(text), call("set_move_permission", **args), tool("set_move_permission", perm_result(args)),
            call("inspect_desk"), tool("inspect_desk", res)] + action_steps(res)


def conv_save():
    base = random_baseline()
    msgs = [user(save_text()), call("save_baseline")]
    r = random.random()
    if r < 0.2:
        err = random.choice([{"error": "사람·손이 보여 기준을 저장하지 않음. 책상에서 손을 뗀 뒤 다시 요청"},
                             {"error": "감시할 물품(책·컵·병)이 보이지 않아 기존 기준을 유지함"},
                             {"error": "카메라 프레임을 얻지 못해 기존 기준을 유지함"},
                             {"error": "사용자가 기준 덮어쓰기를 취소함"}])
        return msgs + [tool("save_baseline", err), say(f"기준을 저장하지 못했어요. {err['error']}.")]
    desc = ", ".join(f"{item_ko(i)}({ {'left': '왼쪽', 'center': '가운데', 'right': '오른쪽'}[z] })" for i, z in base.items())
    return msgs + [tool("save_baseline", {"ok": True, "baseline": base, "mode": "present"}),
                   say(f"지금 책상 상태를 기억했어요: {desc}.")]


def conv_event():
    r = random.random()
    if r < 0.35:
        base = random_baseline()
        return [user(EVENT_AWAY), call("save_baseline"),
                tool("save_baseline", {"ok": True, "baseline": base, "mode": "away"}),
                say("자리 비움을 시작했어요. 지금 책상 상태를 기억하고 지켜볼게요.")]
    if r < 0.75:
        want = random.choice(["no_change", "touched_no_change", "moved_only", "missing_only", "missing_and_moved",
                              "hold"])
        res, _ = random_inspection(want)
        msgs = [user(EVENT_BACK), call("inspect_desk"), tool("inspect_desk", res)]
        return msgs + ([say(describe_inspection(res))] if res["status"] != "ok" else action_steps(res))
    peak = round(random.uniform(0.5, 1.5), 2)
    want = random.choice(["no_change", "touched_no_change", "moved_only", "missing_only", "missing_and_moved"])
    res, _ = random_inspection(want, mode="away")
    res["touch_events"] = (res["touch_events"] or []) + [{"time": res["time"], "peak_g": peak}]
    msgs = [user(EVENT_SHOCK.format(peak=peak)), call("inspect_desk"), tool("inspect_desk", res)]
    return msgs + action_steps(res, shock=True)


def conv_last():
    msgs = [user(last_text()), call("get_last_inspection")]
    if random.random() < 0.15:
        return msgs + [tool("get_last_inspection", {"error": "아직 검사 기록이 없음"}),
                       say("아직 검사한 기록이 없어요. 책상 확인을 먼저 요청해 주세요.")]
    res, _ = random_inspection()
    return msgs + [tool("get_last_inspection", res), say(f"마지막 검사({res['time']}) 결과예요. {describe_inspection(res)}")]


def conv_no_tool():
    r = random.random()
    if r < 0.22:
        return [user(random.choice(COLOR_Q)), say(COLOR_REPLY)]
    if r < 0.47:
        return [user(random.choice(UNSUPPORTED)), say(UNSUP_REPLY)]
    if r < 0.72:  # LED 색·깃발 올리기·알림을 직접 시키는 말: 검사 결과로만 바뀐다고 설명
        return [user(forbidden_manual_text()), say(MANUAL_REPLY)]
    if r < 0.9:  # 맞장구·잡담: 호출 없이 짧게
        return [user(random.choice(CHAT)), say(CHAT_REPLY)]
    return [user(random.choice(GREETINGS)), say(GREET_REPLY)]


def conv_manual_off():
    """끄기·내리기는 안전한 동작이라 검사 없이 바로 실행한다."""
    name = random.choice(["set_led", "set_flag"])
    args = {"color": "off"} if name == "set_led" else {"up": False}
    reply = {"ok": True, "reply": f"ACK {random.randint(1, 999)} " + ("LED off" if name == "set_led" else "SERVO 10"),
             "rtt_ms": round(random.uniform(3, 15), 1), "attempts": 1}
    done = "LED를 껐어요." if name == "set_led" else "경고 깃발을 내렸어요."
    return [user(off_text(name)), call(name, **args), tool(name, reply), say(done)]


# v2 비율 (1차 학습 오류 분석 후 composite·last·no_tool·manual_off를 늘림)
GENERATORS = [(conv_check, 0.24), (conv_permission, 0.15), (conv_no_tool, 0.16), (conv_event, 0.11),
              (conv_save, 0.09), (conv_composite, 0.13), (conv_last, 0.09), (conv_manual_off, 0.03)]


def cut(msgs):
    """학습할 assistant 단계 하나를 골라 그 뒤를 자른다. 최종 보고 단계를 조금 더 자주 고른다."""
    idx = [i for i, m in enumerate(msgs) if m["role"] == "assistant"]
    weights = [1.0] * len(idx)
    weights[-1] = 1.5
    k = random.choices(idx, weights)[0]
    return msgs[:k + 1]


def norm(s):
    return "".join(s.lower().split()).rstrip("?!.")


def load_eval_texts(path):
    """평가셋 문장 (삭제 표시한 것은 제외). 학습 데이터에서 같은 문장을 뺄 때 쓴다."""
    from evalset import load
    return {norm(it["text"]) for it in load(path)} if path and os.path.exists(path) else set()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=1500)
    p.add_argument("--out", default="train.jsonl")
    p.add_argument("--eval", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"))
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--full", action="store_true", help="자르지 않고 대화 전체를 저장 (검수용)")
    args = p.parse_args()
    random.seed(args.seed)

    eval_texts = load_eval_texts(args.eval)
    funcs, weights = zip(*GENERATORS)
    rows, skipped, kinds = [], 0, {}
    while len(rows) < args.n:
        f = random.choices(funcs, weights)[0]
        msgs = f()
        text0 = msgs[0]["content"]
        # 평가 문장과 같으면 버린다 (데이터 누수 방지). 단 [이벤트] 문장은 장치가 만드는 고정 문구라
        # 평가에서도 말투가 아니라 장면 판단을 보므로 거르지 않는다.
        if not text0.startswith("[이벤트]") and norm(text0) in eval_texts:
            skipped += 1
            continue
        if not args.full:
            msgs = cut(msgs)
        kind = f.__name__.replace("conv_", "")
        kinds[kind] = kinds.get(kind, 0) + 1
        rows.append({"kind": kind, "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + msgs})

    with open(args.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    uniq = len({r["messages"][1]["content"] for r in rows})
    print(f"{args.out}: {len(rows)}개 (서로 다른 사용자 문장 {uniq}개, 평가 문장과 겹쳐 제외 {skipped}개)")
    print("유형별:", dict(sorted(kinds.items(), key=lambda kv: -kv[1])))


if __name__ == "__main__":
    main()
