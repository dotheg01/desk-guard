"""llama-server 호출과 에이전트 루프.

chat()과 FunctionGemma 출력 해석은 강의 저장소 bgloh/ai_iot의
FunctionCalling/fc_b_tools_api.py(13주차 Part B)를 바탕으로 고쳐 썼다.
바뀐 점: llama-server의 timings(토큰/초)를 기록하고, 실행은 DeskTools.run()(Guardrails)에 맡긴다.
"""
import json
import re
import time

import requests

FG_CALL = re.compile(r"<start_function_call>\s*call:(\w+)\{(.*?)\}?\s*(?:<end_function_call>|$)", re.S)
FG_ARG = re.compile(r"(\w+):(?:<escape>(.*?)<escape>|([^,}]*))", re.S)


def _fg_value(text):
    v = text.strip()
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    if v.lstrip("-").isdigit():
        return int(v)
    if v.startswith("[") and v.endswith("]"):  # zones 배열
        return [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
    return v


def parse_functiongemma(content):
    """서버가 tool_calls로 바꿔 주지 못한 FunctionGemma 출력을 직접 해석한다."""
    m = FG_CALL.search(content or "")
    if not m:
        return []
    args = {}
    for key, text, raw in FG_ARG.findall(m.group(2)):
        if key in args:
            return [{"id": "fg0", "type": "function",
                     "function": {"name": m.group(1), "arguments": "INVALID: " + m.group(2)}}]
        args[key] = _fg_value(text if text else raw)
    return [{"id": "fg0", "type": "function",
             "function": {"name": m.group(1), "arguments": json.dumps(args, ensure_ascii=False)}}]


def dedupe_sentences(text):
    """작은 모델이 같은 문장을 max_tokens까지 반복하는 경우(Jetson 시나리오 5에서 확인)를 정리한다.
    이미 나온 문장은 버리고, 반복 때문에 잘린 마지막 조각도 버린다."""
    import re
    parts = re.split(r"(?<=[.!?。])\s+", text.strip())
    seen, out = set(), []
    for i, p in enumerate(parts):
        key = p.strip()
        if not key or key in seen:
            continue
        if i == len(parts) - 1 and len(parts) > 3 and not re.search(r"[.!?。)]$", key):
            continue  # 반복하다 max_tokens에서 잘린 꼬리
        seen.add(key)
        out.append(key)
    return " ".join(out)


def chat(url, messages, tools, max_tokens=256):
    """(assistant 메시지, 걸린 초, timings) — timings는 llama-server가 주는 토큰 수·속도."""
    body = {"messages": messages, "tools": tools, "temperature": 0, "max_tokens": max_tokens,
            "stop": ["<end_function_call>"]}
    t0 = time.time()
    resp = requests.post(f"{url}/v1/chat/completions", json=body, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    msg = data["choices"][0]["message"]
    if not msg.get("tool_calls"):
        calls = parse_functiongemma(msg.get("content"))
        if calls:
            msg = {"role": "assistant", "content": "", "tool_calls": calls}
    return msg, time.time() - t0, data.get("timings", {})


def parse_arguments(call):
    raw = call["function"].get("arguments") or "{}"
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None  # 실행기가 오류로 돌려준다


def run_agent(llm, messages, tools, executor, max_steps=6, verbose=True):
    """도구 호출이 끝날 때까지 LLM ↔ 실행기를 반복한다.

    llm: (messages, tools) → (msg, sec, timings) 를 돌려주는 함수 (실제 서버 또는 MockLLM)
    반환: 최종 답변, LLM 호출 기록(steps)
    """
    steps = []
    for step in range(1, max_steps + 1):
        msg, sec, timings = llm(messages, tools)
        calls = msg.get("tool_calls") or []
        steps.append({"step": step, "sec": round(sec, 3), "tool_calls": len(calls),
                      "tokens_per_s": timings.get("predicted_per_second"),
                      "predicted_n": timings.get("predicted_n"), "prompt_n": timings.get("prompt_n")})
        if verbose:
            tps = timings.get("predicted_per_second")
            print(f"   [LLM {step}회차, {sec:.2f}s{f', {tps:.1f} tok/s' if tps else ''}] tool_calls {len(calls)}개")
        if not calls:
            content = dedupe_sentences(msg.get("content") or "")
            messages.append({"role": "assistant", "content": content})
            return content, steps
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for i, call in enumerate(calls):
            name = call["function"]["name"]
            args = parse_arguments(call)
            result = executor.run(name, args if args is not None else "INVALID")
            if verbose:
                mark = "차단" if "error" in result else "실행"
                print(f"   [도구·{mark}] {name}({json.dumps(args, ensure_ascii=False)}) -> "
                      f"{json.dumps(result, ensure_ascii=False)[:200]}")
            messages.append({"role": "tool", "tool_call_id": call.get("id", f"c{step}_{i}"), "name": name,
                             "content": json.dumps(result, ensure_ascii=False)})
        if getattr(executor, "policy_complete", None) and executor.policy_complete():
            answer = executor.final_answer()  # 정책 액션을 다 했으면 더 묻지 않고 끝낸다 (Guardrail)
            if verbose:
                print("   [종료] 검사 결과에 맞는 액션 완료")
            messages.append({"role": "assistant", "content": answer})
            return answer, steps
    return "(도구 호출 횟수 제한에 걸려 중단했습니다)", steps


def server_llm(url, max_tokens=256):
    return lambda messages, tools: chat(url, messages, tools, max_tokens)
