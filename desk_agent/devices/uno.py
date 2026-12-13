"""Arduino Uno 연결 (Lab.1 프로토콜 확장, arduino/desk_uno/desk_uno.ino와 짝).

Jetson → Uno : "LED <rid> <color>", "SERVO <rid> <deg>", "LIGHT"
Uno → Jetson : "ACK <rid> LED <color>", "ACK <rid> SERVO <deg>", "ERR <rid> ...", "LIGHT <0~1023>"
이벤트       : "BTN PRESSED", "BTN RELEASED", "READY"

수신은 스레드 하나가 전담한다. 응답(ACK/ERR/LIGHT)은 대기 중인 요청에 넘기고,
이벤트(BTN ...)는 on_event 콜백으로 보낸다 (Lab.2 mqtt_bridge.py의 두 스레드 구조).
"""
import queue
import random
import threading
import time


class UnoBase:
    def __init__(self, on_event=None):
        self.on_event = on_event or (lambda line: None)
        self._rid = 0
        self._lock = threading.Lock()

    def next_rid(self):
        with self._lock:
            self._rid = (self._rid + 1) % 10000
            return self._rid

    # 하위 클래스가 구현: 한 줄 보내고 expect로 시작하는 응답을 기다린다
    def query(self, line, expect, timeout):
        raise NotImplementedError

    def command(self, kind, value, timeout=1.0, retries=1):
        """LED/SERVO 명령. 같은 값을 다시 설정하는 것이라 재전송해도 상태가 꼬이지 않는다."""
        rid = self.next_rid()
        line = f"{kind} {rid} {value}"
        t0 = time.perf_counter()
        for attempt in range(retries + 1):
            reply = self.query(line, expect=(f"ACK {rid} ", f"ERR {rid} "), timeout=timeout)
            if reply != "TIMEOUT":
                break
        rtt_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"ok": reply.startswith("ACK"), "reply": reply, "rtt_ms": rtt_ms, "attempts": attempt + 1}

    def read_light(self, timeout=1.0):
        reply = self.query("LIGHT", expect=("LIGHT ",), timeout=timeout)
        try:
            return int(reply.split()[1])
        except (IndexError, ValueError):
            return None

    def close(self):
        pass


class Uno(UnoBase):
    def __init__(self, port, baud=115200, on_event=None):
        super().__init__(on_event)
        import serial
        self.ser = serial.Serial(port, baud, timeout=0.1)
        self.replies = queue.Queue()
        self._write_lock = threading.Lock()
        self._stop = threading.Event()
        self.reader = threading.Thread(target=self._read_loop, daemon=True)
        self.reader.start()
        time.sleep(2)  # 포트를 열면 Uno가 리셋된다 (Lab.1 2초 대기). 부팅 중 READY는 수신 스레드가 받는다

    def _read_loop(self):
        buf = b""
        while not self._stop.is_set():
            try:
                buf += self.ser.read(64)
            except (OSError, TypeError, ValueError):  # 포트가 닫히거나 USB가 빠짐
                if not self._stop.is_set():
                    self.on_event("PORT ERROR")
                return
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode(errors="ignore").strip()
                if not line:
                    continue
                if line.startswith("BTN ") or line == "READY":
                    try:
                        self.on_event(line)
                    except Exception as e:  # noqa: BLE001 — 콜백 오류로 읽기 스레드가 죽으면 버튼이 안 먹는다
                        print(f"[uno] 이벤트 처리 오류 {line}: {e!r}")
                else:
                    self.replies.put(line)

    def query(self, line, expect, timeout):
        with self._write_lock:
            while not self.replies.empty():  # 지난 요청의 늦은 응답은 버린다
                self.replies.get_nowait()
            self.ser.write((line + "\n").encode())
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    reply = self.replies.get(timeout=max(0.0, deadline - time.time()))
                except queue.Empty:
                    break
                if reply.startswith(expect):
                    return reply
            return "TIMEOUT"

    def close(self):
        self._stop.set()
        self.reader.join(timeout=0.5)
        self.ser.close()


class FakeUno(UnoBase):
    """Arduino 없이 개발할 때 쓰는 가짜 장치. 상태를 기억해 화면에 보여 준다."""

    def __init__(self, on_event=None, light=600, verbose=True):
        super().__init__(on_event)
        self.light = light
        self.led = "off"
        self.servo = 100
        self.verbose = verbose
        self.drop_next = 0  # 테스트용: 다음 n번 응답을 보내지 않음 (무응답 시험)

    def query(self, line, expect, timeout):
        parts = line.split()
        if self.drop_next > 0:
            self.drop_next -= 1
            reply = "TIMEOUT"
        elif parts[0] == "LIGHT":
            reply = f"LIGHT {self.light + random.randint(-5, 5)}"
        elif parts[0] == "LED" and len(parts) == 3 and parts[2] in ("green", "red", "blue", "yellow", "off"):
            self.led = parts[2]
            reply = f"ACK {parts[1]} LED {parts[2]}"
        elif parts[0] == "SERVO" and len(parts) == 3 and parts[2].isdigit() and 0 <= int(parts[2]) <= 180:
            self.servo = int(parts[2])
            reply = f"ACK {parts[1]} SERVO {parts[2]}"
        else:
            reply = f"ERR {parts[1] if len(parts) > 1 else '-'} {line}"
        if self.verbose:
            print(f"      (가짜 Uno) -> {line} | <- {reply}")
        return reply

    def press_button(self):
        self.on_event("BTN PRESSED")
        self.on_event("BTN RELEASED")
