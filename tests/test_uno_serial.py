"""실제 Uno 클래스(pyserial, 수신 스레드)를 가상 시리얼(pty) 위의 펌웨어 흉내와 붙여 시험한다.
펌웨어 흉내는 arduino/desk_uno/desk_uno.ino의 프로토콜을 그대로 따른다."""
import os
import threading
import time

import pytest

serial = pytest.importorskip("serial")
pty = pytest.importorskip("pty")

from desk_agent.devices.uno import Uno  # noqa: E402


class FirmwareSim(threading.Thread):
    def __init__(self, fd, drop_first_led=False):
        super().__init__(daemon=True)
        self.fd = fd
        self.drop_first_led = drop_first_led
        self.led = "off"
        self.running = True

    def send(self, line):
        os.write(self.fd, (line + "\n").encode())

    def run(self):
        time.sleep(0.3)  # 포트가 열린 뒤 부팅 완료 (실제 Uno는 약 1.5초)
        self.send("READY")
        buf = b""
        while self.running:
            try:
                chunk = os.read(self.fd, 64)
            except OSError:
                return
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                cmd = raw.decode().strip()
                parts = cmd.split()
                if cmd == "LIGHT":
                    self.send("LIGHT 512")
                elif len(parts) == 3 and parts[0] == "LED":
                    if self.drop_first_led:
                        self.drop_first_led = False
                        continue
                    if parts[2] in ("green", "red", "blue", "yellow", "off"):
                        self.led = parts[2]
                        self.send(f"BTN PRESSED")  # 응답 사이에 이벤트가 끼어드는 경우
                        self.send(f"ACK {parts[1]} LED {parts[2]}")
                    else:
                        self.send(f"ERR {parts[1]} {cmd}")
                elif len(parts) == 3 and parts[0] == "SERVO":
                    deg = int(parts[2]) if parts[2].isdigit() else -1
                    self.send(f"ACK {parts[1]} SERVO {deg}" if 0 <= deg <= 180 else f"ERR {parts[1]} {cmd}")
                elif parts:
                    self.send(f"ERR - {cmd}")


@pytest.fixture
def board():
    master, slave = pty.openpty()
    events = []
    sim = FirmwareSim(master)
    sim.start()
    uno = Uno(os.ttyname(slave), on_event=events.append)
    yield uno, sim, events
    sim.running = False
    uno.close()


def test_led_servo_light_and_events(board):
    uno, sim, events = board
    r = uno.command("LED", "yellow")
    assert r["ok"] and r["reply"].endswith("LED yellow") and sim.led == "yellow"
    assert uno.command("SERVO", 100)["ok"]
    bad = uno.command("SERVO", 200)
    assert not bad["ok"] and bad["reply"].startswith("ERR")
    assert uno.read_light() == 512
    time.sleep(0.2)
    assert "READY" in events and "BTN PRESSED" in events  # 이벤트는 응답과 섞이지 않고 콜백으로 간다


def test_retry_after_lost_reply():
    master, slave = pty.openpty()
    sim = FirmwareSim(master, drop_first_led=True)
    sim.start()
    uno = Uno(os.ttyname(slave))
    r = uno.command("LED", "red", timeout=0.3, retries=1)
    assert r["ok"] and r["attempts"] == 2
    sim.running = False
    uno.close()
