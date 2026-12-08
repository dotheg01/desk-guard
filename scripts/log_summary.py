"""요청 로그(logs/requests.jsonl) → 전체 루프 응답 시간과 구간별 지연, Guardrail 차단 통계.

    python3 scripts/log_summary.py logs/requests.jsonl
구간: 비전(촬영+YOLO), LLM(호출 합계), 액추에이터 RTT, 전체. 중앙값과 p95를 낸다.
"""
import json
import statistics
import sys
from collections import Counter


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(len(v) * q))] if v else None


def summarize(path):
    recs = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    total, llm, vision, rtt, tps = [], [], [], [], []
    blocked, missing = Counter(), 0
    for r in recs:
        total.append(r["total_s"] * 1000)
        llm.append(sum(s["sec"] for s in r["llm_steps"]) * 1000)
        for v in r["timing"].get("vision", []):
            if v.get("capture_ms") is not None:
                vision.append(v["capture_ms"])
        for c in r["calls"]:
            if c["blocked"]:
                blocked[c["name"]] += 1
            if c["name"] in ("set_led", "set_flag") and "rtt_ms" in c["result"]:
                rtt.append(c["result"]["rtt_ms"])
        tps += [s["tokens_per_s"] for s in r["llm_steps"] if s.get("tokens_per_s")]
        missing += bool(r.get("missing_actions"))
    print(f"요청 {len(recs)}개")
    for name, vals in (("전체 루프", total), ("LLM 합계", llm), ("비전(촬영+YOLO)", vision), ("Serial RTT", rtt)):
        if vals:
            print(f"  {name:16s} 중앙값 {statistics.median(vals):8.1f} ms   p95 {pct(vals, 0.95):8.1f} ms   n={len(vals)}")
    if tps:
        print(f"  LLM 생성 속도    평균 {statistics.mean(tps):.1f} tok/s")
    print(f"  Guardrail 차단   {sum(blocked.values())}건 {dict(blocked)}")
    print(f"  정책상 빠진 액션이 있던 요청 {missing}건")


if __name__ == "__main__":
    summarize(sys.argv[1] if len(sys.argv) > 1 else "logs/requests.jsonl")
