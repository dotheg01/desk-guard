"""평가셋 항목 → 기대 대화(호출 순서 + 각 도구의 모의 결과).

평가셋 한 줄은 팀이 손으로 쓴다. 검사가 들어가는 항목은 장면(scene)만 적으면,
검사 결과와 기대 액션은 실행 코드(desk_agent.judge)로 계산한다. 그래서 정책을 바꿔도 평가셋이 따라간다.

항목 형식 (JSONL 한 줄)
  {"id": "E001", "category": "check", "text": "책상 좀 봐줘",
   "scene": {"baseline": {"book": "left", "cup": "center"}, "now": {"cup": "right"},
             "permissions": {}, "touches": 1, "hold": null}}
  {"id": "E020", "category": "permission", "text": "머그잔은 옮겨도 돼",
   "expect": [{"name": "set_move_permission", "arguments": {"item": "cup", "allowed": true}}]}
  {"id": "E040", "category": "no_call", "text": "날씨 알려줘", "expect": []}

  category: check / event / composite / permission / save / last / no_call / manual(LED 끄기·깃발 내리기)
  scene.hold: null 또는 no_baseline · too_dark · person · unstable · camera
  scene.shock: true면 자리 비움 중 충격 검사 (mode=away, 알림만)
  composite: expect(정책 호출) 다음에 scene 검사와 액션이 이어진다.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from desk_agent.config import ITEMS  # noqa: E402
from desk_agent.judge import expected_actions, judge  # noqa: E402

ACTIONS = ("set_led", "set_flag", "send_alert")


def inspection_from_scene(scene):
    base = scene.get("baseline")
    now = scene.get("now", {})
    hold = scene.get("hold")
    observed = {"items": dict(now), "absent": [i for i in ITEMS if i not in now],
                "unstable": [], "person": hold == "person"}
    if hold == "unstable":
        item = next(iter(base))
        observed["unstable"] = [item]
        observed["items"].pop(item, None)
        observed["absent"] = [i for i in observed["absent"] if i != item]
    touches = [{"time": "14:02:11", "peak_g": 0.21}] * int(scene.get("touches", 0))
    if scene.get("shock"):
        touches = touches + [{"time": "14:05:40", "peak_g": 0.82}]
    res = judge(None if hold == "no_baseline" else base, observed, scene.get("permissions", {}), touches,
                True, hold == "too_dark", frame_ok=hold != "camera")
    res.update(request_id="eval", mode="away" if scene.get("shock") else "present", light=520, time="14:10:00")
    return res


def ack(name, args):
    if name == "send_alert":
        return {"ok": True, "topic": "aiot-hs/team00/desk/alert"}
    if name == "set_led":
        return {"ok": True, "reply": f"ACK 1 LED {args['color']}", "rtt_ms": 6.0, "attempts": 1}
    return {"ok": True, "reply": f"ACK 1 SERVO {100 if args['up'] else 10}", "rtt_ms": 6.0, "attempts": 1}


def perm_result(args):
    if args.get("item") not in ITEMS:
        return {"error": f"등록되지 않은 물품: {args.get('item')}. 가능한 물품: {list(ITEMS)}"}
    perms = {args["item"]: args.get("zones", "any")} if args.get("allowed") else {}
    return {"ok": True, "permissions": perms, "applies_from": "next_inspection"}


def expand(item):
    """기대 대화: [{"name", "arguments", "result", "group"}...]. group이 같은 연속 호출은 순서 무관."""
    steps = []
    for e in item.get("expect", []):
        name, args = e["name"], e.get("arguments", {})
        if name == "set_move_permission":
            result = perm_result(args)
        elif name == "save_baseline":
            result = {"ok": True, "baseline": (item.get("scene") or {}).get("baseline") or {"book": "left"},
                      "mode": "present"}
        elif name == "get_last_inspection":
            result = inspection_from_scene(item["scene"]) if item.get("scene") else {"error": "아직 검사 기록이 없음"}
        elif name in ("set_led", "set_flag"):
            result = ack(name, args)
        else:
            result = {"ok": True}
        steps.append({"name": name, "arguments": args, "result": result, "group": None})
    if item.get("scene") and item["category"] in ("check", "event", "composite"):
        res = inspection_from_scene(item["scene"])
        steps.append({"name": "inspect_desk", "arguments": {}, "result": res, "group": None})
        exp = expected_actions(res, mode=res["mode"], shock=bool(item["scene"].get("shock")))
        acts = []
        if exp["led"]:
            acts.append(("set_led", {"color": exp["led"]}))
        if exp["flag"] is not None:
            acts.append(("set_flag", {"up": exp["flag"]}))
        if exp["alert"]:
            acts.append(("send_alert", {"level": exp["alert"]}))
        for name, args in acts:
            steps.append({"name": name, "arguments": args, "result": ack(name, args), "group": "actions"})
    return steps


def first_expect(item):
    """13·14주차 fc_eval과 같은 '첫 호출' 정답 (없으면 [])."""
    steps = expand(item)
    return [{"name": steps[0]["name"], "arguments": steps[0]["arguments"]}] if steps else []


DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval")


def _files(path):
    if os.path.isdir(path):
        return sorted(os.path.join(path, f) for f in os.listdir(path) if f.endswith(".jsonl"))
    return [path]


def load_raw(path=DEFAULT_DIR):
    """삭제 표시한 문항까지 모두 읽는다 (검수 통계용). 각 항목에 '_file'을 붙인다."""
    items = []
    for fp in _files(path):
        for n, line in enumerate(open(fp, encoding="utf-8"), 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                it = json.loads(line)
            except json.JSONDecodeError as e:
                raise SystemExit(f"{fp}:{n} JSON 오류: {e}")
            it["_file"] = os.path.basename(fp)
            it["_line"] = n
            items.append(it)
    return items


def load(path=DEFAULT_DIR):
    """평가에 쓰는 문항 (review가 deleted인 것은 뺀다). path는 파일 또는 폴더(finetune/eval/*.jsonl)."""
    return [it for it in load_raw(path) if it.get("review") != "deleted"]


def validate(items):
    """형식 검사: 아이디 중복, 카테고리, 필수 필드, 알 수 없는 물품·구역."""
    problems, seen = [], set()
    cats = {"check", "event", "composite", "permission", "save", "last", "no_call", "manual"}
    for it in items:
        where = f"{it.get('_file', '')}:{it.get('_line', '')} {it.get('id')}"
        if it.get("source") not in ("ai_draft", "team"):
            problems.append(f"{where}: source는 ai_draft 또는 team")
        if it.get("source") == "ai_draft" and it.get("review") not in ("todo", "ok", "edited", "deleted"):
            problems.append(f"{where}: review는 todo / ok / edited / deleted 중 하나")
        if it.get("id") in seen:
            problems.append(f"{where}: id 중복")
        seen.add(it.get("id"))
        if it.get("category") not in cats:
            problems.append(f"{where}: category 오류 {it.get('category')}")
        if not it.get("text"):
            problems.append(f"{where}: text 없음")
        if it.get("category") in ("check", "event", "composite") and not it.get("scene"):
            problems.append(f"{where}: scene 필요")
        if it.get("category") in ("permission", "save", "last", "composite") and not it.get("expect"):
            problems.append(f"{where}: expect 필요")
        try:
            expand(it)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{where}: 장면 계산 실패 {e}")
    return problems


NEW_TARGET = {"A": 39, "B": 35}  # 새로 쓸 문항 수 (docs/EVAL_ASSIGNMENT.md)
COLOR_KO = {"green": "초록", "red": "빨강", "blue": "파랑", "yellow": "노랑", "off": "끄기"}


def describe(it):
    """사람이 읽는 정답: 기대 호출 순서와 검사 결과."""
    steps = expand(it)
    if not steps:
        return "호출 없이 답변"
    parts = []
    for s in steps:
        a = s["arguments"]
        if s["name"] == "inspect_desk":
            r = s["result"]
            parts.append(f"inspect_desk → {r['status']}"
                         + (f"({r['hold_reason']})" if r["status"] == "hold" else f"({r['verdict']})"))
        elif s["name"] == "set_led":
            parts.append(f"LED {COLOR_KO[a['color']]}")
        elif s["name"] == "set_flag":
            parts.append("깃발 " + ("올림" if a["up"] else "내림"))
        elif s["name"] == "send_alert":
            parts.append(f"알림 {a['level']}")
        else:
            parts.append(f"{s['name']}({json.dumps(a, ensure_ascii=False)})" if a else s["name"])
    return " → ".join(parts)


def main():
    import argparse
    from collections import Counter
    p = argparse.ArgumentParser(description="평가셋 형식 확인·검수 현황·정답 미리보기")
    p.add_argument("path", nargs="?", default=DEFAULT_DIR, help="파일 또는 폴더 (기본: finetune/eval)")
    p.add_argument("--show", nargs="*", metavar="ID", help="정답 미리보기. ID를 주면 그 문항만, 없으면 전부")
    args = p.parse_args()

    raw = load_raw(args.path)
    if args.show is not None:
        for it in raw:
            if args.show and it.get("id") not in args.show:
                continue
            mark = " [삭제]" if it.get("review") == "deleted" else ""
            print(f"{it.get('id'):8s} {it.get('category'):10s} {it.get('text')}{mark}\n         정답: {describe(it)}")
        return

    problems = validate(raw)
    live = [it for it in raw if it.get("review") != "deleted"]
    print(f"평가에 쓰는 문항 {len(live)}개 (목표 126)", dict(Counter(i["category"] for i in live)))
    for f in sorted({i["_file"] for i in raw}):
        mine = [i for i in raw if i["_file"] == f]
        review = Counter(i.get("review") for i in mine if i.get("source") == "ai_draft")
        team = [i for i in mine if i.get("source") == "team"]
        print(f"\n[{f}]")
        print(f"  AI 초안 검수: 남음 {review.get('todo', 0)} · 그대로 {review.get('ok', 0)} · "
              f"고침 {review.get('edited', 0)} · 삭제 {review.get('deleted', 0)}")
        goal = NEW_TARGET.get(f.replace(".jsonl", ""))
        print(f"  팀 작성: {len(team)}" + (f"/{goal}개" if goal else "개"), dict(Counter(i["category"] for i in team)))
    print("\n" + ("\n".join(problems) if problems else "형식 문제 없음"))
    if problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
