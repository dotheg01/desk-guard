"""에이전트 메인: 이벤트 큐 + Perceive-Plan-Act 루프.

입력 세 갈래가 하나의 큐로 들어오고, 한 번에 한 요청씩 처리한다.
  - 터미널 명령 (사용자)
  - 휴대폰 MQTT desk/cmd (사용자)
  - 장치 이벤트: Uno 스위치(자리 비움/복귀), IMU 큰 충격 (자동 루프)

요청마다 대화는 새로 시작한다 [system, user]. 상태(기준·정책·마지막 결과)는 도구가 가지고 있으므로
"다시 확인해 줘" 같은 말도 앞 대화 없이 처리되고, 학습·평가 조건과 실행 조건이 같아진다.

사용 예 (보드 없이):
    python3 -m desk_agent.agent --fake --llm mock          # 전부 가짜 장치 + 규칙 흉내 LLM
    python3 -m desk_agent.agent --fake --llm http://<jetson>:8080   # 가짜 장치 + 실제 LLM 서버
Jetson에서:
    python3 -m desk_agent.agent --uno /dev/ttyACM0 --imu N33-1234 --model models/desk_yolo11n_fp16.engine
"""
import argparse
import json
import os
import queue
import threading
import time

from .config import Config
from .executor import DeskTools
from .llm import run_agent, server_llm
from .mock_llm import mock_llm
from .sensors import ImuMonitor
from .store import StateStore
from .tools import SYSTEM_PROMPT, TOOLS

EVENT_AWAY = "[이벤트] 자리 비움 버튼이 눌렸다"
EVENT_BACK = "[이벤트] 복귀 버튼이 눌렸다"
EVENT_SHOCK = "[이벤트] 자리 비움 중 큰 충격 감지 (peak {peak:.2f}g)"


class Agent:
    def __init__(self, cfg, tools, llm, log_path, verbose=True):
        self.cfg = cfg
        self.tools = tools
        self.llm = llm
        self.log_path = log_path
        self.verbose = verbose
        self.inbox = queue.Queue()
        self.counter = 0
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)

    # ---------- 입력 ----------
    def on_uno_event(self, line):
        if line != "BTN PRESSED":
            return
        store = self.tools.store
        if store["mode"] == "away":
            store.data.update({"mode": "present", "returned_at": time.time()})
            store.save()
            self.inbox.put(("event", EVENT_BACK, False))
        else:
            self.inbox.put(("event", EVENT_AWAY, False))  # save_baseline 성공 시 mode=away

    def on_shock(self, event):
        if self.tools.store["mode"] != "away":
            return
        now = time.time()
        if now - getattr(self, "_last_shock", 0.0) < self.cfg.imu.shock_cooldown_s:
            return  # 실물 시험에서 두드릴 때마다 검사가 4번 연속 쌓였음 → 쿨다운
        self._last_shock = now
        text = EVENT_SHOCK.format(peak=event["peak_g"])
        threading.Timer(self.cfg.imu.shock_settle_s, lambda: self.inbox.put(("event", text, True))).start()

    def on_mqtt_command(self, text):
        self.inbox.put(("mqtt", text, False))

    # ---------- 처리 ----------
    def _check_away_reply(self, text, reply):
        """자리 비움 버튼인데 기준 저장이 실패했으면, 모델이 '시작했어요'라고 해도 실패로 바로잡는다."""
        if text != EVENT_AWAY:
            return reply
        calls = [c for c in self.tools.ctx["calls"] if c["name"] == "save_baseline"]
        if calls and not any(not c["blocked"] for c in calls):
            why = calls[-1]["result"].get("error", "")
            fixed = f"자리 비움을 시작하지 못했어요 ({why}). 물건이 잘 보이게 두고 버튼을 다시 눌러 주세요."
            if self.verbose:
                print(f"   [바로잡음] 기준 저장 실패 → 답변 교체")
            return fixed
        return reply

    def handle(self, source, text, shock=False):
        self.counter += 1
        rid = f"{time.strftime('%H%M%S')}-{self.counter:03d}"
        self.tools.begin_request(rid, source, shock=shock)
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": text}]
        if self.verbose:
            print(f"\n[{rid}] ({source}) {text}")
        t0 = time.perf_counter()
        try:
            reply, steps = run_agent(self.llm, messages, TOOLS, self.tools, self.cfg.agent.max_steps, self.verbose)
        except Exception as e:  # LLM 서버 오류: 장치는 건드리지 않고 알린다
            reply, steps = f"(LLM 요청 실패: {e})", []
        total = time.perf_counter() - t0
        reply = self._check_away_reply(text, reply)
        missing = self.tools.missing_actions()
        record = {"request_id": rid, "source": source, "input": text, "reply": reply,
                  "total_s": round(total, 3), "llm_steps": steps, "calls": self.tools.ctx["calls"],
                  "inspection": self.tools.ctx["inspection"], "expected": self.tools.ctx["expected"],
                  "missing_actions": missing, "timing": self.tools.ctx["timing"]}
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        if self.verbose:
            print(f"답변: {reply}   (총 {total:.2f}s)")
            if missing:
                print(f"   [경고] 정책상 필요한데 실행되지 않은 액션: {missing}")
        return record

    def loop(self):
        while True:
            source, text, shock = self.inbox.get()
            if source == "quit":
                return
            self.handle(source, text, shock)


def build(args, cfg):
    """장치 구성. --fake면 전부 가짜, 아니면 옵션별로 실제 장치를 연다."""
    store = StateStore(args.state or cfg.agent.state_path)
    holder = {}

    def relay(method):
        """장치 콜백 → 에이전트. 에이전트가 만들어지기 전에 온 이벤트(Uno READY 등)는 무시한다."""
        def call(*a):
            agent = holder.get("agent")
            if agent is not None:
                getattr(agent, method)(*a)
        return call
    imu_monitor = ImuMonitor(cfg.imu, on_shock=relay("on_shock"))

    if args.fake or not args.uno:
        from .devices.uno import FakeUno
        uno = FakeUno(on_event=relay("on_uno_event"), verbose=args.verbose_devices)
    else:
        from .devices.uno import Uno
        uno = Uno(args.uno, on_event=relay("on_uno_event"))

    if args.fake or not args.imu:
        from .devices.imu_ble import FakeImu
        imu_dev = FakeImu(imu_monitor)
    else:
        from .devices.imu_ble import BleImu
        imu_dev = BleImu(imu_monitor, args.imu)
    imu_dev.start()

    if args.fake or not args.model:
        from .devices.camera import FakeCamera
        camera = FakeCamera()
    else:
        from .devices.camera import YoloCamera
        camera = YoloCamera(args.model, device=args.camera, zone_bounds=cfg.vision.zone_bounds)

    if args.fake or args.no_mqtt:
        from .devices.notifier import FakeNotifier
        notifier = FakeNotifier(verbose=args.verbose_devices)
    else:
        from .devices.notifier import MqttNotifier
        notifier = MqttNotifier(cfg.mqtt, on_command=relay("on_mqtt_command"))

    tools = DeskTools(cfg, store, camera, uno, imu_monitor, notifier)
    llm = mock_llm if args.llm == "mock" else server_llm(args.llm, cfg.agent.max_tokens)
    agent = Agent(cfg, tools, llm, args.log or cfg.agent.log_path)
    holder["agent"] = agent
    return agent, {"uno": uno, "imu": imu_dev, "camera": camera, "notifier": notifier}


FAKE_HELP = """가짜 장치 명령 (--fake일 때):
  :scene book=left cup=center bottle=right   가짜 카메라 장면 설정 (person=1, flicker=cup 가능)
  :btn            스위치 누름 (자리 비움 ↔ 복귀)
  :bump 0.2       책상 흔들기 (0.5 이상이면 큰 충격)
  :dark / :bright 조도 바꾸기
  :state          저장된 상태 보기"""


def fake_command(line, devices, agent):
    cmd, *rest = line[1:].split()
    cam, uno, imu = devices["camera"], devices["uno"], devices["imu"]
    if cmd == "scene":
        items, person, flicker = {}, False, []
        for kv in rest:
            k, v = kv.split("=")
            if k == "person":
                person = v == "1"
            elif k == "flicker":
                flicker = v.split(",")
            else:
                items[k] = v
        cam.set_scene(items, person, flicker)
        print(f"   장면: {cam.scene}")
    elif cmd == "btn":
        uno.press_button()
    elif cmd == "bump":
        imu.bump(float(rest[0]) if rest else 0.2)
    elif cmd == "dark":
        uno.light = 120
    elif cmd == "bright":
        uno.light = 600
    elif cmd == "state":
        print(json.dumps(agent.tools.store.data, ensure_ascii=False, indent=1))
    else:
        print(FAKE_HELP)


class Console:
    """터미널 입력 스레드. 확인 질문(HITL)이 대기 중이면 다음 줄을 그 답으로 쓴다."""

    def __init__(self, agent, devices, fake):
        self.agent, self.devices, self.fake = agent, devices, fake
        self.answers = queue.Queue()
        self.pending = threading.Event()

    def confirm(self, question):
        self.pending.set()
        print(f"   [확인] {question} (y/n)")
        try:
            # 한글 자판 상태에서 y를 누르면 'ㅛ'가 들어간다 (실물 시험에서 확인)
            return self.answers.get(timeout=60).strip().lower() in ("y", "yes", "ㅛ", "네", "응", "예")
        except queue.Empty:
            return False
        finally:
            self.pending.clear()

    def read_loop(self):
        while True:
            try:
                line = input().strip()
            except (EOFError, KeyboardInterrupt):
                line = "q"
            if self.pending.is_set():
                self.answers.put(line)
            elif line.lower() == "q":
                self.agent.inbox.put(("quit", "", False))
                return
            elif line.startswith(":") and self.fake:
                fake_command(line, self.devices, self.agent)
            elif line:
                self.agent.inbox.put(("user", line, False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--llm", default="http://localhost:8080", help="llama-server 주소 또는 mock")
    p.add_argument("--fake", action="store_true", help="모든 장치를 가짜로")
    p.add_argument("--uno", help="Uno 시리얼 포트 (예: /dev/ttyACM0)")
    p.add_argument("--imu", help="Nano 33 BLE 이름 (예: N33-1234)")
    p.add_argument("--model", help="YOLO 모델 (.pt/.onnx/.engine)")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--no-mqtt", action="store_true")
    p.add_argument("--state", help="상태 JSON 경로")
    p.add_argument("--log", help="요청 로그 JSONL 경로")
    p.add_argument("--yes", action="store_true", help="기준 덮어쓰기 확인을 묻지 않음 (자동 시험용)")
    p.add_argument("--quiet-devices", action="store_true", help="가짜 장치 출력 숨김")
    args = p.parse_args()
    args.verbose_devices = not args.quiet_devices

    cfg = Config()
    agent, devices = build(args, cfg)
    console = Console(agent, devices, args.fake)
    if not args.yes:
        agent.tools.confirm = console.confirm
    print("명령 예: 지금 책상 기억해 줘 / 책상 확인해 줘 / 컵은 옮겨도 돼 (q: 종료)")
    if args.fake:
        print(FAKE_HELP)
    threading.Thread(target=console.read_loop, daemon=True).start()
    try:
        agent.loop()
    except KeyboardInterrupt:
        pass
    finally:
        uno = devices["uno"]  # 끝낼 때 장치를 안전 상태로 (13주차 finally 원칙)
        uno.command("LED", "off")
        uno.command("SERVO", cfg.actuator.flag_down_deg)
        devices["notifier"].close()
        uno.close()
        if devices.get("imu") is not None:
            devices["imu"].stop()


if __name__ == "__main__":
    main()
