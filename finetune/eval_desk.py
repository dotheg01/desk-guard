"""함수 호출 평가 (튜닝 전후, 모델별 비교).

14주차 fc_eval.py(첫 호출 채점, 오류 4종)를 확장했다.
  - 첫 호출 정확도: fc_eval과 같은 기준 → 실습 결과와 바로 비교 가능
  - 전체 대화 정확도: 모델의 호출에 평가셋의 모의 결과를 돌려주며 끝까지 진행, 기대 호출 순서와 모두 같고
    마지막에 호출 없이 답하면 정답. 연속된 액션(LED·깃발·알림)은 순서를 따지지 않는다.
  - send_alert는 level만 채점한다 (message는 자유 문장).
장치는 움직이지 않는다.

사용 예:
    python3 finetune/eval_desk.py --llm mock --tag rule-baseline
    python3 finetune/eval_desk.py --llm http://localhost:8080 --tag q06-ft
결과: results/results_<tag>.json
"""
import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from desk_agent.llm import parse_arguments, server_llm  # noqa: E402
from desk_agent.mock_llm import mock_llm  # noqa: E402
from desk_agent.tools import SYSTEM_PROMPT, TOOLS  # noqa: E402
from evalset import expand, load  # noqa: E402


def normalize(args):
    out = {}
    for k, v in (args or {}).items():
        if isinstance(v, str) and v.strip().lstrip("-").isdigit():
            v = int(v)
        elif isinstance(v, str) and v.strip().lower() in ("true", "false"):
            v = v.strip().lower() == "true"
        elif isinstance(v, str):
            v = v.strip().lower()
        elif isinstance(v, list):
            v = sorted(str(x).lower() for x in v)
        out[k] = v
    return out


def same_call(name, args, step):
    if name != step["name"]:
        return False
    a, e = normalize(args), normalize(step["arguments"])
    if name == "send_alert":
        return a.get("level") == e.get("level") and bool(a.get("message"))
    if name == "set_move_permission":  # zones를 생략한 것과 빈 목록은 같게 본다
        for d in (a, e):
            if not d.get("zones"):
                d.pop("zones", None)
    return a == e


def grade_first(expect_first, got):
    if expect_first is None:
        return "ok" if got is None else "unwanted_call"
    if got is None:
        return "no_call"
    if got[0] != expect_first["name"]:
        return "wrong_tool"
    return "ok" if same_call(got[0], got[1], expect_first) else "wrong_args"


def run_item(llm, item, max_steps=8):
    steps = expand(item)
    remaining = list(steps)
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": item["text"]}]
    first, trace, t_total, tps = None, [], 0.0, []
    verdict = None
    for _ in range(max_steps):
        msg, sec, timings = llm(messages, TOOLS)
        t_total += sec
        if timings.get("predicted_per_second"):
            tps.append(timings["predicted_per_second"])
        calls = msg.get("tool_calls") or []
        if first is None:
            first = (calls[0]["function"]["name"], parse_arguments(calls[0]) or {}) if calls else None
            first = first or "none"
        if not calls:
            trace.append({"answer": (msg.get("content") or "")[:200]})
            verdict = "ok" if not remaining else "stopped_early"
            break
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for i, c in enumerate(calls):
            name, args = c["function"]["name"], parse_arguments(c) or {}
            trace.append({"call": name, "arguments": args})
            # 다음 기대 호출: 같은 group(액션 묶음)이면 남은 것 중 아무거나
            candidates = remaining[:1]
            if remaining and remaining[0]["group"]:
                g = remaining[0]["group"]
                candidates = [s for s in remaining if s["group"] == g]
            match = next((s for s in candidates if same_call(name, args, s)), None)
            if match is None:
                verdict = "extra_call" if not remaining else "wrong_step"
                break
            remaining.remove(match)
            messages.append({"role": "tool", "tool_call_id": c.get("id", f"e{i}"), "name": name,
                             "content": json.dumps(match["result"], ensure_ascii=False)})
        if verdict:
            break
    verdict = verdict or "too_many_steps"
    first_exp = {"name": steps[0]["name"], "arguments": steps[0]["arguments"]} if steps else None
    got_first = None if first in (None, "none") else first
    return {"id": item.get("id"), "category": item["category"], "text": item["text"],
            "first": grade_first(first_exp, got_first), "full": verdict, "sec": round(t_total, 2),
            "tokens_per_s": round(sum(tps) / len(tps), 1) if tps else None,
            "expected": [s["name"] for s in steps], "trace": trace}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--llm", default="http://localhost:8080", help="llama-server 주소 또는 mock")
    p.add_argument("--data", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval"),
                   help="평가셋 파일 또는 폴더 (기본: finetune/eval/*.jsonl)")
    p.add_argument("--tag", default="model")
    p.add_argument("--outdir", default="results")
    p.add_argument("--verbose", action="store_true")
    args = p.parse_args()

    llm = mock_llm if args.llm == "mock" else server_llm(args.llm)
    items = load(args.data)
    rows = []
    t0 = time.time()
    for n, item in enumerate(items, 1):
        try:
            r = run_item(llm, item)
        except Exception as e:  # noqa: BLE001  서버 오류도 결과로 남긴다
            r = {"id": item.get("id"), "category": item["category"], "text": item["text"], "first": "error",
                 "full": "error", "sec": 0, "tokens_per_s": None, "expected": [], "trace": [str(e)[:200]]}
        rows.append(r)
        mark = "O" if r["full"] == "ok" else "X"
        if args.verbose or r["full"] != "ok":
            print(f"[{n:3d}/{len(items)}] {mark} first={r['first']:13s} full={r['full']:14s} {r['sec']:5.2f}s  "
                  f"{item['text']}\n        기대 {r['expected']}\n        실제 {r['trace']}")

    n = len(rows)
    first_ok = sum(r["first"] == "ok" for r in rows)
    full_ok = sum(r["full"] == "ok" for r in rows)
    by_cat = defaultdict(lambda: [0, 0])
    for r in rows:
        by_cat[r["category"]][0] += r["full"] == "ok"
        by_cat[r["category"]][1] += 1
    tps = [r["tokens_per_s"] for r in rows if r["tokens_per_s"]]
    print(f"\n===== 결과: {args.tag} ({n}문항, {time.time() - t0:.0f}s) =====")
    print(f"첫 호출 정확도   {first_ok}/{n} = {first_ok / n * 100:.1f}%")
    print(f"전체 대화 정확도 {full_ok}/{n} = {full_ok / n * 100:.1f}%")
    print("첫 호출 오류:", dict(Counter(r["first"] for r in rows if r["first"] != "ok")))
    print("전체 대화 오류:", dict(Counter(r["full"] for r in rows if r["full"] != "ok")))
    for cat, (ok, tot) in sorted(by_cat.items()):
        print(f"  {cat:11s} {ok}/{tot}")
    print(f"문항당 평균 LLM 시간 {sum(r['sec'] for r in rows) / n:.2f}s"
          + (f", 평균 {sum(tps) / len(tps):.1f} tok/s" if tps else ""))

    os.makedirs(args.outdir, exist_ok=True)
    out = os.path.join(args.outdir, f"results_{args.tag}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"tag": args.tag, "n": n, "first_acc": first_ok / n, "full_acc": full_ok / n,
                   "by_category": {k: {"ok": v[0], "total": v[1]} for k, v in by_cat.items()}, "items": rows},
                  f, ensure_ascii=False, indent=1)
    print("저장:", out)


if __name__ == "__main__":
    main()
