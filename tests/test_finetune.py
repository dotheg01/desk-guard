import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "finetune"))

from eval_desk import run_item  # noqa: E402
from evalset import expand, load, validate  # noqa: E402

from desk_agent.tools import TOOL_NAMES  # noqa: E402

EVAL = os.path.join(ROOT, "finetune", "eval")


def oracle_for(item):
    """평가셋의 기대 호출을 그대로 내는 가짜 모델 → 평가기가 100%를 줘야 한다."""
    steps = expand(item)
    queue = list(steps)

    def llm(messages, tools):
        if not queue:
            return {"role": "assistant", "content": "완료"}, 0.0, {}
        s = queue.pop(0)
        args = dict(s["arguments"])
        if s["name"] == "send_alert":
            args["message"] = "알림"
        call = {"id": "o", "type": "function",
                "function": {"name": s["name"], "arguments": json.dumps(args, ensure_ascii=False)}}
        return {"role": "assistant", "content": "", "tool_calls": [call]}, 0.0, {}
    return llm


def test_eval_set_valid():
    assert validate(load(EVAL)) == []


def test_oracle_scores_100():
    for item in load(EVAL):
        r = run_item(oracle_for(item), item)
        assert r["full"] == "ok" and r["first"] == "ok", (item["id"], r)


def test_generator_uses_real_tools(tmp_path):
    out = tmp_path / "train.jsonl"
    subprocess.run([sys.executable, os.path.join(ROOT, "finetune", "make_desk_data.py"), "--n", "200",
                    "--seed", "7", "--out", str(out)], check=True, capture_output=True)
    rows = [json.loads(line) for line in open(out, encoding="utf-8")]
    assert len(rows) == 200
    eval_texts = {i["text"] for i in load(EVAL)}
    for r in rows:
        msgs = r["messages"]
        assert msgs[0]["role"] == "system" and msgs[-1]["role"] == "assistant"
        if not msgs[1]["content"].startswith("[이벤트]"):
            assert msgs[1]["content"] not in eval_texts  # 데이터 누수 없음 (장치 이벤트 고정 문구는 예외)
        for m in msgs:
            for c in m.get("tool_calls") or []:
                assert c["function"]["name"] in TOOL_NAMES


def test_deleted_items_are_skipped(tmp_path):
    from evalset import load, load_raw
    f = tmp_path / "X.jsonl"
    f.write_text('{"id": "a", "source": "ai_draft", "review": "deleted", "category": "no_call", "text": "x", "expect": []}\n'
                 '{"id": "b", "source": "team", "category": "no_call", "text": "y", "expect": []}\n', encoding="utf-8")
    assert [i["id"] for i in load(str(tmp_path))] == ["b"]
    assert len(load_raw(str(tmp_path))) == 2


def test_item_words_unambiguous():
    from make_desk_data import ITEM_WORDS, UNKNOWN_ITEMS, ZONE_WORDS
    words = [w for ws in ITEM_WORDS.values() for w in ws]
    assert len(words) == len(set(words))
    assert not set(words) & set(UNKNOWN_ITEMS)
    zones = [z for zs in ZONE_WORDS.values() for z in zs]
    assert len(zones) == len(set(zones))
