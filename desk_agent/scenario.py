"""시연 시나리오 자동 실행기 (가짜 장치).

같은 시나리오를 MockLLM 또는 실제 llama-server로 돌려, 루프 전체가 기대 동작을 하는지 확인한다.
보드 없이 LLM만 Jetson(또는 PC의 llama-server)에서 돌릴 때 '루프 안 정확도'를 재는 데에도 쓴다.

    python3 -m desk_agent.scenario --llm mock
    python3 -m desk_agent.scenario --llm http://<jetson-ip>:8080
"""
import argparse
import json
import os
import tempfile
import time

from .agent import EVENT_AWAY, EVENT_BACK, Agent
from .config import Config
from .devices.camera import FakeCamera
from .devices.notifier import FakeNotifier
from .devices.uno import FakeUno
from .executor import DeskTools
from .llm import server_llm
from .mock_llm import mock_llm
from .sensors import ImuMonitor
from .store import StateStore

BASE = {"book": "left", "cup": "center", "bottle": "right"}

# (설명, 장면, 흔들림 peak 목록, 입력 출처, 입력 문장, 기대 LED, 기대 깃발, 기대 알림)
SCENARIOS = [
    ("자리 비움 → 기준 저장", BASE, [], "event", EVENT_AWAY, None, None, None),
    ("복귀: 책 누락 + 컵 이동 + 흔들림 → 노랑", {"cup": "right", "bottle": "right"}, [0.2], "event", EVENT_BACK,
     "yellow", True, "warning"),
    ("컵 허용 후 재검사 → 빨강", {"cup": "right", "bottle": "right"}, [], "user", "컵은 옮겨도 돼. 다시 확인해 줘",
     "red", True, "warning"),
    ("지난 결과 조회 → 액션 없음", {"cup": "right", "bottle": "right"}, [], "user", "아까 결과 다시 말해 줘",
     None, None, None),
    ("원상복구 → 초록", BASE, [], "user", "책상 확인해 줘", "green", False, None),
    ("손이 가림 → 보류", dict(BASE, person=True), [], "user", "책상 확인해 줘", None, None, None),
    ("없는 기능 → 호출 없음", BASE, [], "user", "음악 틀어 줘", None, None, None),
]


def make_rig(llm, state_path, log_path):
    cfg = Config()
    store = StateStore(state_path)
    imu = ImuMonitor(cfg.imu)
    now = time.time()
    for i in range(20):
        imu.feed(0, 0, 1.0, now - 1 + i * 0.01)
    uno = FakeUno(verbose=False)
    tools = DeskTools(cfg, store, FakeCamera(), uno, imu, FakeNotifier(verbose=False))
    return Agent(cfg, tools, llm, log_path, verbose=False), imu, uno


def bump(imu, peak):
    t = time.time()
    for k, a in enumerate((1.0, 1.0 + peak, 1.0 + peak / 2, 1.0, 1.0)):
        imu.feed(0, 0, a, t + k * 0.05)
    imu.feed(0, 0, 1.0, t + 2.0)


def run(llm, verbose=True):
    tmp = tempfile.mkdtemp()
    agent, imu, uno = make_rig(llm, os.path.join(tmp, "state.json"), os.path.join(tmp, "log.jsonl"))
    cam = agent.tools.camera
    passed, rows = 0, []
    for desc, scene, bumps, source, text, led, flag, alert in SCENARIOS:
        scene = dict(scene)
        person = scene.pop("person", False)
        cam.set_scene(scene, person)
        for p in bumps:
            bump(imu, p)
        if text == EVENT_BACK:
            agent.tools.store.data.update(mode="present", returned_at=time.time() + 1)
        uno.led, uno.servo = "off", 10
        before = (uno.led, uno.servo, len(agent.tools.notifier.sent))
        rec = agent.handle(source, text, shock=False)
        got_led = uno.led if uno.led != before[0] else None
        got_flag = None if uno.servo == before[1] else uno.servo == agent.cfg.actuator.flag_up_deg
        calls = [c["name"] for c in rec["calls"] if not c["blocked"]]
        if "set_flag" in calls and got_flag is None:
            got_flag = uno.servo == agent.cfg.actuator.flag_up_deg
        sent = agent.tools.notifier.sent[before[2]:]
        got_alert = sent[-1]["level"] if sent else None
        ok = (got_led, got_flag, got_alert) == (led, flag, alert)
        passed += ok
        rows.append({"scenario": desc, "ok": ok, "expected": [led, flag, alert], "got": [got_led, got_flag, got_alert],
                     "blocked": [c["name"] for c in rec["calls"] if c["blocked"]], "reply": rec["reply"],
                     "total_s": rec["total_s"]})
        if verbose:
            print(f"[{'O' if ok else 'X'}] {desc}\n     기대 {[led, flag, alert]} / 실제 {[got_led, got_flag, got_alert]}"
                  f"  ({rec['total_s']:.2f}s)\n     답변: {rec['reply']}")
    if verbose:
        print(f"\n시나리오 {passed}/{len(SCENARIOS)} 통과")
    return passed, rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--llm", default="mock")
    p.add_argument("--out", help="결과 JSON 저장 경로")
    args = p.parse_args()
    llm = mock_llm if args.llm == "mock" else server_llm(args.llm)
    passed, rows = run(llm)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"llm": args.llm, "passed": passed, "total": len(rows), "rows": rows}, f,
                      ensure_ascii=False, indent=1)



if __name__ == "__main__":
    main()
