"""카메라 실시간 미리보기 — 카메라 위치·각도를 맞출 때 쓴다.

화면에 구역 경계선(노란 선)과 유예 폭(옅은 띠), YOLO 검출 상자를 계속 그린다.
YOLO는 별도 스레드에서 돌아서 CPU 추론이 느려도 영상은 끊기지 않는다 (상자는 조금 늦게 따라온다).

실행:  python3 scripts/camera_preview.py            (Jetson 모니터에 창, 기본: 카메라 0, conf 0.25)
       python3 scripts/camera_preview.py --web      (화면 없는 SSH·VS Code 원격: 브라우저로 http://<Jetson IP>:8080)
       python3 scripts/camera_preview.py --camera 1 --conf 0.10
키(창): q 종료 · y YOLO 켜기/끄기 · + / - conf 0.05씩 조절 · s 현재 화면 저장(results/preview_*.jpg)
데이터 수집: --collect dataset/raw 를 붙이면 [snap] 버튼(창에서는 c 키)이 상자·선 없는 원본 프레임을 저장한다.
       --auto 2 를 붙이면 2초마다 자동 저장 (물건을 옮기며 찍을 때).
웹:    http://.../ 영상 · /save 화면 저장 · /conf?v=0.3 기준 바꾸기 · /yolo YOLO 켜기/끄기
"""
import argparse
import os
import socket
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
        color = (0, 200, 0) if conf >= CFG.vision.threshold(name) and hit else (0, 165, 255) if hit else (160, 160, 160)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        cx = (x1 + x2) // 2
        cv2.circle(frame, (cx, (y1 + y2) // 2), 4, color, -1)


def serve_web(port, get_jpeg, on_save, det, on_snap=lambda: "--collect 없이 실행됨"):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlparse

    page = (b"<html><body style='background:#222;color:#eee;font-family:sans-serif'>"
            b"<img src='/stream' style='max-width:100%'><p>"
            b"<a style='color:#9cf' href='/save' target='r'>[save]</a> "
            b"<a style='color:#9cf' href='/yolo' target='r'>[yolo on/off]</a> "
            b"<a style='color:#fc6' href='/snap' target='r'>[snap raw]</a> "
            b"conf: " + b" ".join(f"<a style='color:#9cf' href='/conf?v={v}' target='r'>{v}</a>".encode()
                                    for v in (0.1, 0.2, 0.25, 0.3, 0.4, 0.5)) +
            b"</p><iframe name='r' style='width:100%;height:60px;border:0;color:#eee'></iframe></body></html>")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _text(self, msg):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode())

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(page)
            elif u.path == "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
                self.end_headers()
                try:
                    while True:
                        jpg = get_jpeg()
                        if jpg:
                            self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                        time.sleep(0.05)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            elif u.path == "/snap":
                self._text(on_snap())
            elif u.path == "/save":
                self._text(on_save())
            elif u.path == "/yolo" and det:
                det.enabled = not det.enabled
                det.boxes = []
                self._text(f"YOLO {'on' if det.enabled else 'off'}")
            elif u.path == "/conf" and det:
                det.conf = float(parse_qs(u.query).get("v", [det.conf])[0])
                self._text(f"conf >= {det.conf:.2f}")
            else:
                self.send_error(404)

    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "<Jetson IP>"
    print(f"브라우저로 열기: http://{ip}:{port}   (VS Code 원격이면 http://localhost:{port} 도 됨)  · 종료 Ctrl+C")
    return srv


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--model", default="yolo11n.pt")
    p.add_argument("--conf", type=float, default=0.25)
    p.add_argument("--no-yolo", action="store_true")
    p.add_argument("--web", action="store_true", help="창 대신 브라우저로 보기 (화면 없는 원격 접속용)")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--collect", default=None, help="원본 프레임 저장 폴더 (YOLO 학습 데이터 수집)")
    p.add_argument("--auto", type=float, default=0, help="--collect와 함께: N초마다 자동 저장")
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
    latest = {"view": None, "raw": None, "n": 0, "last_snap": time.time()}
    if a.collect:
        os.makedirs(a.collect, exist_ok=True)
        latest["n"] = len([f for f in os.listdir(a.collect) if f.endswith(".jpg")])

    def snap():
        if not a.collect:
            return "--collect 폴더 없이 실행됨"
        if latest["raw"] is None:
            return "아직 화면 없음"
        latest["n"] += 1
        path = os.path.join(a.collect, f"desk_{time.strftime('%m%d_%H%M%S')}_{latest['n']:04d}.jpg")
        cv2.imwrite(path, latest["raw"])
        latest["last_snap"] = time.time()
        msg = f"원본 저장 {latest['n']}장째: {path}"
        print(msg)
        return msg

    def save():
        if latest["view"] is None:
            return "아직 화면 없음"
        path = f"results/preview_{time.strftime('%H%M%S')}.jpg"
        cv2.imwrite(path, latest["view"])
        msg = f"저장: {path} {[(n, round(c, 2)) for n, c, _ in (det.boxes if det else [])]}"
        print(msg)
        return msg

    def jpeg():
        v = latest["view"]
        return cv2.imencode(".jpg", v, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes() if v is not None else None

    if a.web:
        serve_web(a.port, jpeg, save, det, snap)
    else:
        print("q 종료 · y YOLO 켜기/끄기 · +/- conf 조절 · s 화면 저장")
    print(f"초록 = 대상 물품이고 실제 판정 기준(conf {CFG.vision.conf_threshold}) 이상, 주황 = 대상이지만 기준 미만, 회색 = 다른 물체")

    t_last, fps = time.time(), 0.0
    try:
        loop(a, cap, det, latest, save, snap, t_last, fps)
    except KeyboardInterrupt:
        pass
    if det:
        det.running = False
    cap.release()
    if not a.web:
        cv2.destroyAllWindows()
    print("종료")
    os._exit(0)  # 웹 서버·YOLO 스레드가 남아 있으면 Ctrl+C 때 'terminate called' 메시지가 나와서 바로 끝낸다


def loop(a, cap, det, latest, save, snap, t_last, fps):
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
        latest["raw"] = frame
        if a.collect and a.auto > 0 and time.time() - latest["last_snap"] >= a.auto:
            snap()
        view = frame.copy()
        draw_zones(view)
        if det and det.enabled:
            draw_boxes(view, det.boxes)
        h, w = view.shape[:2]
        info = f"{w}x{h}  {fps:.0f} fps"
        if det:
            info += f"  YOLO {'on' if det.enabled else 'off'} conf>={det.conf:.2f} {det.infer_ms:.0f} ms"
        if a.collect:
            info += f"  saved {latest['n']}"
        cv2.putText(view, info, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
        latest["view"] = view
        if a.web:
            time.sleep(0.01)
            continue
        cv2.imshow("desk-guard camera preview", view)

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("s"):
            save()
        if key == ord("c"):
            snap()
        if det and key == ord("y"):
            det.enabled = not det.enabled
            det.boxes = []
        if det and key in (ord("+"), ord("=")):
            det.conf = min(0.95, det.conf + 0.05)
        if det and key in (ord("-"), ord("_")):
            det.conf = max(0.05, det.conf - 0.05)


if __name__ == "__main__":
    main()
