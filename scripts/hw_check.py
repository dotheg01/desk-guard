"""보드 사용 시간용 장치 점검 — 장치마다 따로 확인하고 결과를 results/hw_check_<시각>.json에 남긴다.

    python3 scripts/hw_check.py uno --port /dev/ttyACM0      # LED 5색·서보·조도·RTT, 스위치 10초 대기
    python3 scripts/hw_check.py imu --name N33-DESK          # BLE 연결, 20초 수신율·손실, 흔들기 감지
    python3 scripts/hw_check.py camera --model yolo11n.pt    # 프레임 확인, YOLO 검출, 구역선 그린 사진 저장
    python3 scripts/hw_check.py light --port /dev/ttyACM0    # 조도 30초 기록 (밝음·어두움 기준 정하기)
    python3 scripts/hw_check.py all --port /dev/ttyACM0 --name N33-DESK --model yolo11n.pt

각 단계의 기대 출력과 실패 시 확인할 것을 함께 출력한다. 워크북처럼 출력은 그대로 보고서 근거로 쓴다.
"""
import argparse
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from desk_agent.config import Config  # noqa: E402

CFG = Config()
REPORT = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "checks": {}}


def ok(msg):
    print(f"  [O] {msg}")


def bad(msg, hint):
    print(f"  [X] {msg}\n      확인: {hint}")


def check_uno(port):
    from desk_agent.devices.uno import Uno
    print(f"\n== Uno ({port}) ==")
    events = []
    try:
        uno = Uno(port, on_event=events.append)
    except Exception as e:  # noqa: BLE001
        bad(f"포트 열기 실패: {e}", "ls /dev/ttyACM*, dialout 그룹(Lab.1 27번 슬라이드), 다른 프로그램이 포트 사용 중인지 fuser -v")
        REPORT["checks"]["uno"] = {"ok": False, "error": str(e)}
        return
    res = {"ready": "READY" in events, "commands": [], "rtt_ms": []}
    print("  READY 수신" if res["ready"] else "  READY 못 받음 (스케치 업로드·115200 bps 확인)")
    for color in ("red", "green", "blue", "yellow", "off"):
        r = uno.command("LED", color)
        res["commands"].append({"cmd": f"LED {color}", **r})
        res["rtt_ms"].append(r["rtt_ms"])
        (ok if r["ok"] else lambda m: bad(m, "RGB 배선·COMMON_ANODE"))(f"LED {color} → {r['reply']} ({r['rtt_ms']} ms)")
        time.sleep(0.6)
    for deg in (CFG.actuator.flag_up_deg, CFG.actuator.flag_down_deg):
        r = uno.command("SERVO", deg)
        res["commands"].append({"cmd": f"SERVO {deg}", **r})
        (ok if r["ok"] else lambda m: bad(m, "서보 D9·전원"))(f"SERVO {deg} → {r['reply']}")
        time.sleep(0.8)
    r = uno.command("SERVO", 200)
    (ok if not r["ok"] else lambda m: bad(m, "스케치 범위 검사"))(f"범위 밖 SERVO 200 → {r['reply']} (ERR이 정상)")
    light = uno.read_light()
    res["light"] = light
    (ok if light is not None else lambda m: bad(m, "CdS A0 배선"))(f"LIGHT → {light}")
    for _ in range(20):
        r = uno.command("LED", "off")
        res["rtt_ms"].append(r["rtt_ms"])
    res["rtt_median_ms"] = statistics.median(res["rtt_ms"])
    print(f"  RTT 중앙값 {res['rtt_median_ms']:.1f} ms (n={len(res['rtt_ms'])})")
    print("  스위치를 10초 안에 한 번 눌렀다 떼 보세요...")
    events.clear()
    t0 = time.time()
    while time.time() - t0 < 10 and "BTN RELEASED" not in events:
        time.sleep(0.05)
    res["button"] = list(events)
    (ok if "BTN PRESSED" in events else lambda m: bad(m, "스위치 D6·풀업"))(f"스위치 이벤트 {events}")
    uno.close()
    res["ok"] = all(c["ok"] for c in res["commands"]) and light is not None
    REPORT["checks"]["uno"] = res


def check_light(port, seconds=30):
    from desk_agent.devices.uno import Uno
    from desk_agent.sensors import LightMonitor
    print(f"\n== 조도 {seconds}초 기록 — 손으로 가리거나 불을 꺼 보세요 ==")
    uno = Uno(port)
    mon = LightMonitor(CFG.light)
    rows = []
    t0 = time.time()
    while time.time() - t0 < seconds:
        v = uno.read_light()
        if v is not None:
            dark = mon.update(v)
            rows.append({"t": round(time.time() - t0, 2), "raw": v, "ema": round(mon.ema, 1), "dark": dark})
            print(f"\r  raw {v:4d}  ema {mon.ema:6.1f}  {'어두움(보류)' if dark else '밝음'}   ", end="")
        time.sleep(0.2)
    print()
    uno.close()
    raws = [r["raw"] for r in rows]
    REPORT["checks"]["light"] = {"min": min(raws), "max": max(raws), "dark_on": CFG.light.dark_on,
                                 "dark_off": CFG.light.dark_off, "samples": rows}
    print(f"  최소 {min(raws)} / 최대 {max(raws)}. 현재 기준 dark_on {CFG.light.dark_on}, dark_off {CFG.light.dark_off} "
          "→ 강의실 조명에서 판정이 보류되지 않는지 확인하고 config.py에 반영")


def check_imu(name, seconds=20):
    from desk_agent.devices.imu_ble import BleImu
    from desk_agent.sensors import ImuMonitor
    print(f"\n== IMU BLE ({name}) — 연결 후 {seconds}초 수신, 중간에 책상을 톡톡 쳐 보세요 ==")
    mon = ImuMonitor(CFG.imu)
    ble = BleImu(mon, name)
    ble.start()
    t0 = time.time()
    while time.time() - t0 < 15 and ble.received == 0:
        time.sleep(0.2)
    if ble.received == 0:
        bad("15초 안에 패킷 없음", "보드 전원·DEVICE_NAME·bluetoothctl show, Lab.4 준비 1")
        REPORT["checks"]["imu"] = {"ok": False}
        return
    start_n, start_t = ble.received, time.time()
    time.sleep(seconds)
    n = ble.received - start_n
    rate = n / (time.time() - start_t)
    ev = mon.events_since(0)
    ble.stop()
    ok(f"수신 {n}개, {rate:.1f} Hz, 손실 {ble.lost}개, 정지 |a| {mon.rest:.3f} g")
    (ok if ev else lambda m: bad(m, "touch_on_g 기준이 너무 높은지, 보드가 책상에 단단히 붙었는지"))(f"건드림 이벤트 {ev}")
    REPORT["checks"]["imu"] = {"ok": True, "received": n, "rate_hz": round(rate, 1), "lost": ble.lost,
                               "rest_g": mon.rest, "events": ev}


def check_camera(model, device):
    import cv2
    from desk_agent.devices.camera import YoloCamera
    from desk_agent.judge import stabilize
    print(f"\n== 카메라 {device} + YOLO ({model}) ==")
    cam = YoloCamera(model, device=device)
    frames, width, good, timing = cam.capture(CFG.vision.frames)
    if not good:
        bad("프레임을 읽지 못함", "v4l2-ctl --list-devices, --camera 번호")
        REPORT["checks"]["camera"] = {"ok": False}
        return
    obs = stabilize(frames, width, CFG.vision)
    ok(f"화면 폭 {width}px, 추론 {timing['infer_ms']} ms")
    for i, dets in enumerate(frames[:1]):
        for d in dets:
            print(f"      {d.label:8s} {d.conf:.2f} {tuple(round(x) for x in d.box)}")
    print(f"  안정화 결과: {obs}")
    ok_, frame = cam.cap.read()
    os.makedirs("results", exist_ok=True)
    path = f"results/camera_zones_{time.strftime('%H%M%S')}.jpg"
    if ok_:
        h = frame.shape[0]
        for b in CFG.vision.zone_bounds:  # 구역 경계와 유예 폭을 그려 책상 테이프 위치와 맞춘다
            x = int(b * width)
            m = int(CFG.vision.boundary_margin * width)
            cv2.line(frame, (x, 0), (x, h), (0, 255, 255), 2)
            cv2.rectangle(frame, (x - m, 0), (x + m, h), (0, 128, 255), 1)
        for d in frames[-1]:
            x1, y1, x2, y2 = map(int, d.box)
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f"{d.label} {d.conf:.2f}", (x1, max(15, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (0, 255, 0), 1)
        cv2.imwrite(path, frame)
        ok(f"구역선 사진 저장: {path}")
    cam.close()
    REPORT["checks"]["camera"] = {"ok": True, "width": width, "timing": timing, "observed": obs, "image": path}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("what", choices=["uno", "imu", "camera", "light", "all"])
    p.add_argument("--port", default="/dev/ttyACM0")
    p.add_argument("--name", default="N33-DESK")
    p.add_argument("--model", default="yolo11n.pt")
    p.add_argument("--camera", type=int, default=0)
    args = p.parse_args()
    if args.what in ("uno", "all"):
        check_uno(args.port)
    if args.what in ("light", "all"):
        check_light(args.port)
    if args.what in ("imu", "all"):
        check_imu(args.name)
    if args.what in ("camera", "all"):
        check_camera(args.model, args.camera)
    os.makedirs("results", exist_ok=True)
    out = f"results/hw_check_{time.strftime('%m%d_%H%M%S')}.json"
    json.dump(REPORT, open(out, "w"), ensure_ascii=False, indent=1, default=str)
    print(f"\n저장: {out}")


if __name__ == "__main__":
    main()
