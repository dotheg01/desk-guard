"""센서 신호 처리 (순수 로직). Lab.1 Part D(EMA, 히스테리시스)와 Lab.4 Part D(Jetson이 판단)를 따른다."""
import math
import threading
import time

from .config import ImuConfig, LightConfig


class LightMonitor:
    """조도 값(0~1023, 클수록 밝음)을 EMA로 다듬고 히스테리시스로 '어두움'을 정한다."""

    def __init__(self, cfg: LightConfig):
        self.cfg = cfg
        self.ema = None
        self.dark = False

    def update(self, raw):
        a = self.cfg.ema_alpha
        self.ema = raw if self.ema is None else a * raw + (1 - a) * self.ema
        if not self.dark and self.ema < self.cfg.dark_on:
            self.dark = True
        elif self.dark and self.ema > self.cfg.dark_off:
            self.dark = False
        return self.dark


class ImuMonitor:
    """가속도 크기의 1g 편차로 '건드림'과 '큰 충격'을 찾는다.

    - 편차가 touch_on_g를 넘으면 건드림 시작, touch_off_g 밑으로 내려오면 끝 (히스테리시스).
    - 건드림 하나가 끝나면 {time, peak_g} 이벤트를 기록한다.
    - peak가 shock_g를 넘으면 on_shock 콜백을 부른다 (자리 비움 중 즉시 검사용).
    - 정지 상태의 |a|를 처음 몇 패킷 평균으로 잡아 센서 오프셋을 뺀다.
    스레드: BLE 콜백이 feed()를 부르고, 에이전트가 events_since()를 읽는다.
    """

    def __init__(self, cfg: ImuConfig, on_shock=None, clock=time.time):
        self.cfg = cfg
        self.on_shock = on_shock
        self.clock = clock
        self.lock = threading.Lock()
        self.rest = None            # 정지 상태 |a| (g)
        self._calib = []
        self.active = False
        self.peak = 0.0
        self.start_t = None
        self.last_event_t = -1e9
        self.last_packet_t = None
        self.events = []            # [{"t": epoch, "peak_g": float}]

    def feed(self, ax, ay, az, t=None):
        t = self.clock() if t is None else t
        mag = math.sqrt(ax * ax + ay * ay + az * az)
        with self.lock:
            self.last_packet_t = t
            if self.rest is None:
                self._calib.append(mag)
                if len(self._calib) >= 20:
                    self.rest = sum(self._calib) / len(self._calib)
                return
            dev = abs(mag - self.rest)
            if not self.active and dev > self.cfg.touch_on_g:
                self.active, self.peak, self.start_t = True, dev, t
            elif self.active:
                self.peak = max(self.peak, dev)
                if dev < self.cfg.touch_off_g:
                    self.active = False
                    if t - self.last_event_t >= self.cfg.min_gap_s:
                        event = {"t": self.start_t, "peak_g": round(self.peak, 3)}
                        self.events.append(event)
                        self.last_event_t = t
                        if self.on_shock and self.peak >= self.cfg.shock_g:
                            self.on_shock(event)

    def ok(self):
        with self.lock:
            return self.last_packet_t is not None and self.clock() - self.last_packet_t < self.cfg.stale_s

    def events_since(self, t0):
        with self.lock:
            return [dict(e) for e in self.events if e["t"] >= t0]

    def clear(self):
        with self.lock:
            self.events.clear()


def format_events(events):
    """LLM에 보여 줄 형식: 시각은 HH:MM:SS 문자열."""
    return [{"time": time.strftime("%H:%M:%S", time.localtime(e["t"])), "peak_g": e["peak_g"]}
            for e in events]
