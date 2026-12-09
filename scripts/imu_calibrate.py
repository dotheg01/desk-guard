"""진동(IMU) 기준값 잡기 — 상황별로 흔들림 크기를 재서 touch_on_g / shock_g 를 정한다.

실행:  python3 scripts/imu_calibrate.py --name N33-DESK            (단계마다 Enter를 누르고 10초 동안 그 동작을 한다)
       python3 scripts/imu_calibrate.py --name N33-DESK --sec 15 --repeat 2

단계 (책상 위 실제 시연 배치로, Nano는 평소 붙이는 자리에 고정한 채로):
  1 idle   : 아무도 책상을 안 건드림 (센서 잡음)
  2 near   : 책상 옆을 걷기·의자 앉고 일어나기 (건드림으로 치면 안 되는 주변 진동)
  3 touch  : 물건을 집었다 놓기·살짝 밀기 (건드림으로 잡아야 함)
  4 tap    : 책상을 손가락으로 톡톡 (건드림, 큰 충격은 아님)
  5 shock  : 책상을 손바닥으로 세게 치기·책상 밀기 (큰 충격으로 잡아야 함)

결과: 단계별 0.5초 구간 최대 편차(g)의 분포와 추천 기준값. results/imu_calib_<시각>.json 에 저장.
기준(config.ImuConfig)은 2026-12-09 측정(results/imu_calib_1209_142149.json)으로 정했다.
"""
import argparse
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from desk_agent.config import Config  # noqa: E402
from desk_agent.sensors import ImuMonitor  # noqa: E402

CFG = Config()
STEPS = [
    ("idle", "아무도 책상을 건드리지 마세요 (센서 잡음)"),
    ("near", "책상 옆을 걷거나 의자에 앉았다 일어나세요 (책상은 직접 건드리지 않기)"),
    ("touch", "책·컵·병을 집었다 놓거나 살짝 밀어 보세요"),
    ("tap", "책상을 손가락으로 톡톡 두드리세요"),
    ("shock", "책상을 손바닥으로 세게 치거나 책상을 밀어 보세요"),
]


class Recorder(ImuMonitor):
    """ImuMonitor와 같은 방식(정지 |a| 대비 편차)으로 편차를 시간과 함께 기록한다."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.samples = []
        self.rec = threading.Lock()

    def feed(self, ax, ay, az, t=None):
        super().feed(ax, ay, az, t)
        if self.rest is not None:
            mag = (ax * ax + ay * ay + az * az) ** 0.5
            with self.rec:
                self.samples.append((time.time(), abs(mag - self.rest)))


def window_peaks(samples, t0, t1, win=0.5):
    peaks, cur, start = [], 0.0, t0
    for t, d in samples:
        if t < t0 or t >= t1:
            continue
        while t >= start + win:
            peaks.append(cur)
            cur, start = 0.0, start + win
        cur = max(cur, d)
    peaks.append(cur)
    return peaks


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * (len(xs) - 1) + 0.5))] if xs else 0.0


def summarize(peaks):
    top = sorted(peaks, reverse=True)
    return {"n_windows": len(peaks), "max": round(max(peaks), 3), "p90": round(pct(peaks, 0.9), 3),
            "p50": round(pct(peaks, 0.5), 3), "top5": [round(x, 3) for x in top[:5]]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--name", default=CFG.imu_name if hasattr(CFG, "imu_name") else "N33-DESK")
    p.add_argument("--sec", type=float, default=10)
    p.add_argument("--repeat", type=int, default=1)
    a = p.parse_args()

    from desk_agent.devices.imu_ble import BleImu
    mon = Recorder(CFG.imu)
    ble = BleImu(mon, a.name)
    ble.start()
    print("BLE 연결 기다리는 중... (보드는 가만히 두세요: 처음 20개 패킷으로 정지 상태를 잡습니다)")
    t0 = time.time()
    while mon.rest is None and time.time() - t0 < 30:
        time.sleep(0.2)
    if mon.rest is None:
        sys.exit("30초 안에 IMU 데이터가 없음 (bluetoothctl disconnect, Nano 리셋 후 다시)")
    print(f"정지 |a| = {mon.rest:.3f} g\n")

    result = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "rest_g": round(mon.rest, 4), "sec": a.sec,
              "current": {"touch_on_g": CFG.imu.touch_on_g, "touch_off_g": CFG.imu.touch_off_g,
                          "shock_g": CFG.imu.shock_g}, "steps": {}}
    for key, how in STEPS:
        allp = []
        for r in range(a.repeat):
            input(f"[{key}] {how}\n   준비되면 Enter → {a.sec:.0f}초 측정 ")
            s = time.time()
            time.sleep(a.sec)
            with mon.rec:
                allp += window_peaks(list(mon.samples), s, time.time())
        result["steps"][key] = summarize(allp)
        st = result["steps"][key]
        print(f"   → 최대 {st['max']:.3f} g · 상위 {st['top5']}\n")
    ble.stop()

    S = result["steps"]
    noise = max(S["idle"]["max"], S["near"]["max"])
    touch_on = round(max(0.03, noise * 1.5), 3)
    weak = max(S["touch"]["max"], S["tap"]["max"])        # 건드림 쪽의 가장 큰 값 (이보다 커야 큰 충격)
    strong = sorted(S["shock"]["top5"])[len(S["shock"]["top5"]) // 2] if S["shock"]["top5"] else 0  # 큰 충격 대표값
    shock = round((weak * strong) ** 0.5, 3) if strong > weak > 0 else None
    result["suggest"] = {
        "touch_on_g": touch_on, "touch_off_g": round(touch_on * 0.4, 3), "shock_g": shock,
        "rule": "touch_on = max(idle, near 최대) × 1.5 · shock = 건드림·톡톡 최대와 큰 충격 상위5 중앙값의 기하평균",
        "notes": [],
    }
    n = result["suggest"]["notes"]
    if S["near"]["max"] > touch_on:
        n.append(f"near 최대 {S['near']['max']} g가 touch_on보다 큼 → 주변 진동 일부가 건드림으로 잡힐 수 있음")
    if min(S["touch"]["top5"] or [0]) < touch_on:
        n.append("물건 집기 일부가 touch_on보다 작음 → 아주 살짝 건드리면 놓칠 수 있음 (카메라가 보완)")
    if shock is None:
        n.append("톡톡과 세게 치기가 겹침 → 세게 치기를 더 확실히 하고 다시 측정")

    print("== 결과 ==")
    for k, v in S.items():
        print(f"  {k:6s} 최대 {v['max']:.3f}  상위10% {v['p90']:.3f}  중앙 {v['p50']:.3f}")
    sg = result["suggest"]
    print(f"\n현재: touch_on {CFG.imu.touch_on_g} · touch_off {CFG.imu.touch_off_g} · shock {CFG.imu.shock_g}")
    print(f"추천: touch_on {sg['touch_on_g']} · touch_off {sg['touch_off_g']} · shock {sg['shock_g']}")
    for x in n:
        print("  주의:", x)
    os.makedirs("results", exist_ok=True)
    path = f"results/imu_calib_{time.strftime('%m%d_%H%M%S')}.json"
    json.dump(result, open(path, "w"), ensure_ascii=False, indent=1)
    print("\n저장:", path)


if __name__ == "__main__":
    main()
