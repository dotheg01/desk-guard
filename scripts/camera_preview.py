"""카메라 실시간 미리보기 — 카메라 위치·각도를 맞출 때 쓴다.

화면에 구역 경계선(노란 선)과 유예 폭(옅은 띠), YOLO 검출 상자를 계속 그린다.
YOLO는 별도 스레드에서 돌아서 CPU 추론이 느려도 영상은 끊기지 않는다 (상자는 조금 늦게 따라온다).

실행:  python3 scripts/camera_preview.py            (기본: 카메라 0, conf 0.25)
       python3 scripts/camera_preview.py --camera 1 --conf 0.10
키:    q 종료 · y YOLO 켜기/끄기 · + / - conf 0.05씩 조절 · s 현재 화면 저장(results/preview_*.jpg)
"""
import argparse
import os
import sys
import threading
import time

import cv2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from desk_agent.config import Config  # noqa: E402

CFG = Config()
TARGETS = {"book", "cup", "bottle", "person"}


class Detector(threading.Thread):
    """가장 최근 프레임만 추론해서 결과를 넘겨 준다."""

    def __init__(self, model_path):
        super().__init__(daemon=True)
        from ultralytics import YOLO
        self.model = YOLO(model_path)
        self.conf = 0.25
        self.enabled = True
        self.frame = None
        self.boxes = []
        self.infer_ms = 0.0
        self.lock = threading.Lock()
        self.running = True

    def submit(self, frame):
        with self.lock:
            self.frame = frame

    def run(self):
        while self.running:
            with self.lock:
                frame, self.frame = self.frame, None
            if frame is None or not self.enabled:
                time.sleep(0.01)
                continue
            t0 = time.time()
            r = self.model(frame, conf=self.conf, verbose=False)[0]
            self.infer_ms = (time.time() - t0) * 1000
            self.boxes = [(r.names[int(b.cls)], float(b.conf), [int(v) for v in b.xyxy[0]]) for b in r.boxes]


def draw_zones(frame):
    h, w = frame.shape[:2]
    overlay = frame.copy()
    m = int(CFG.vision.boundary_margin * w)
    for b in CFG.vision.zone_bounds:
        x = int(b * w)
        cv2.rectangle(overlay, (x - m, 0), (x + m, h), (0, 255, 255), -1)
    cv2.addWeighted(overlay, 0.15, frame, 0.85, 0, frame)
    for b in CFG.vision.zone_bounds:
        x = int(b * w)
        cv2.line(frame, (x, 0), (x, h), (0, 255, 255), 2)
    for i, name in enumerate(("left", "center", "right")):
        cv2.putText(frame, name, (int(w * (i / 3 + 0.02)), h - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)


def draw_boxes(frame, boxes):
    for name, conf, (x1, y1, x2, y2) in boxes:
        hit = name in TARGETS
        color = (0, 200, 0) if conf >= CFG.vision.conf_threshold and hit else (0, 165, 255) if hit else (160, 160, 160)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        cx = (x1 + x2) // 2
        cv2.circle(frame, (cx, (y1 + y2) // 2), 4, color, -1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--model", default="yolo11n.pt")
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--no-yolo", action="store_true")
    a = p.parse_args()

    cap = cv2.VideoCapture(a.camera)
    if not cap.isOpened():
        sys.exit(f"카메라 {a.camera}를 열 수 없음 (ls /dev/video* 확인)")
    det = None
    if not a.no_yolo:
        det = Detector(a.model)
        det.conf = a.conf
        det.start()
    os.makedirs("results", exist_ok=True)
    print("q 종료 · y YOLO 켜기/끄기 · +/- conf 조절 · s 화면 저장")
    print(f"초록 = 대상 물품이고 실제 판정 기준(conf {CFG.vision.conf_threshold}) 이상, 주황 = 대상이지만 기준 미만, 회색 = 다른 물체")

    t_last, fps = time.time(), 0.0
    while True:
        ok, frame = cap.read()
        if not ok:
            print("프레임을 못 읽음")
            break
        now = time.time()
        fps = 0.9 * fps + 0.1 * (1 / max(now - t_last, 1e-3))
        t_last = now
        if det:
            det.submit(frame.copy())
        view = frame.copy()
        draw_zones(view)
        if det and det.enabled:
            draw_boxes(view, det.boxes)
        h, w = view.shape[:2]
        info = f"{w}x{h}  {fps:.0f} fps"
        if det:
            info += f"  YOLO {'on' if det.enabled else 'off'} conf>={det.conf:.2f} {det.infer_ms:.0f} ms"
        cv2.putText(view, info, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        cv2.imshow("desk-guard camera preview", view)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("s"):
            path = f"results/preview_{time.strftime('%H%M%S')}.jpg"
            cv2.imwrite(path, view)
            print("저장:", path, [(n, round(c, 2)) for n, c, _ in (det.boxes if det else [])])
        if det and key == ord("y"):
            det.enabled = not det.enabled
            det.boxes = []
        if det and key in (ord("+"), ord("=")):
            det.conf = min(0.95, det.conf + 0.05)
        if det and key in (ord("-"), ord("_")):
            det.conf = max(0.05, det.conf - 0.05)

    if det:
        det.running = False
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
