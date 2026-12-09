"""카메라 + YOLO 검출기.

capture(n) → (frames, width, ok, timing)
  frames: 프레임마다 Detection 리스트, width: 화면 폭(px), ok: 프레임 획득 성공 여부
  timing: {"capture_ms": ..., "infer_ms": [...]} (정밀도별 지연 비교에 사용)

YoloCamera는 Ultralytics를 쓴다. model 경로에 .pt / .onnx / .engine(TensorRT)을 줄 수 있어
같은 코드로 FP32·FP16·INT8 엔진을 바꿔 가며 측정한다.
"""
import random
import time

from ..config import ITEMS, ZONES
from ..judge import Detection


def lens_blocked(cv2, frame, dark_mean=35, flat_std=10):
    """렌즈가 가려졌거나 거의 검은 화면이면 True. 정상 책상 사진은 밝기 표준편차가 19 이상이었다 (데이터 410장)."""
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(g.mean()) < dark_mean or float(g.std()) < flat_std


class YoloCamera:
    def __init__(self, model_path="yolo11n.pt", device=0, imgsz=640, warmup=3,
                 save_path="results/inspect_latest.jpg", zone_bounds=(1 / 3, 2 / 3)):
        import cv2
        from ultralytics import YOLO
        self.cv2 = cv2
        self.cap = cv2.VideoCapture(device)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.save_path = save_path      # 검사할 때마다 마지막 프레임을 상자·구역선과 함께 저장 (VS Code에서 열어 확인)
        self.zone_bounds = zone_bounds
        self.model = YOLO(model_path, task="detect")
        self.imgsz = imgsz
        self.names = self.model.names
        ok, frame = self.cap.read()
        for _ in range(warmup if ok else 0):  # 첫 추론은 느리므로 미리 돌린다
            self.model.predict(frame, imgsz=imgsz, verbose=False)

    def capture(self, n):
        frames, infer_ms, width = [], [], None
        t0 = time.perf_counter()
        for _ in range(5):  # 쉬는 동안 쌓인 옛 프레임을 버린다 (안 버리면 물건을 치우기 전 화면으로 판정)
            self.cap.grab()
        res = None
        for _ in range(n):
            ok, frame = self.cap.read()
            if not ok:
                return [], 0, False, {"capture_ms": None, "infer_ms": []}
            width = frame.shape[1]
            t1 = time.perf_counter()
            res = self.model.predict(frame, imgsz=self.imgsz, verbose=False)[0]
            infer_ms.append((time.perf_counter() - t1) * 1000)
            dets = []
            for box, conf, cls in zip(res.boxes.xyxy.tolist(), res.boxes.conf.tolist(), res.boxes.cls.tolist()):
                dets.append(Detection(self.names[int(cls)], float(conf), tuple(box)))
            if lens_blocked(self.cv2, frame):
                # 렌즈를 손으로 가리면 물건이 모두 '없음'으로 보여 빨강 경고가 났다 (12-09 실물 시험).
                # 화면을 가린 손으로 보고 person을 넣어 '손이 가려 보류'로 처리한다 (판정 규칙·도구 스키마는 그대로).
                dets.append(Detection("person", 1.0, (0.0, 0.0, float(frame.shape[1]), float(frame.shape[0]))))
            frames.append(dets)
        total = (time.perf_counter() - t0) * 1000
        if self.save_path and res is not None:
            self._save(res)
        return frames, width, True, {"capture_ms": round(total, 1), "infer_ms": [round(x, 1) for x in infer_ms]}

    def _save(self, res):
        import os
        try:
            img = res.plot()
            h, w = img.shape[:2]
            for b in self.zone_bounds:
                self.cv2.line(img, (int(b * w), 0), (int(b * w), h), (0, 255, 255), 2)
            self.cv2.putText(img, time.strftime("%H:%M:%S"), (8, h - 10), self.cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            os.makedirs(os.path.dirname(self.save_path) or ".", exist_ok=True)
            self.cv2.imwrite(self.save_path, img)
            hist = os.path.join(os.path.dirname(self.save_path) or ".", "inspect")
            os.makedirs(hist, exist_ok=True)  # 검사마다 시각별 사본도 남긴다 (나중에 판정 근거 확인용)
            self.cv2.imwrite(os.path.join(hist, time.strftime("%m%d_%H%M%S") + ".jpg"), img)
        except Exception:  # noqa: BLE001 — 저장 실패가 판정을 막으면 안 된다
            pass

    def snapshot(self, path):
        ok, frame = self.cap.read()
        if ok:
            self.cv2.imwrite(path, frame)
        return ok

    def close(self):
        self.cap.release()


ZONE_CX = {"left": 100, "center": 300, "right": 500}


class FakeCamera:
    """가짜 카메라: scene을 바꿔 가며 시나리오를 재현한다.

    scene 예: {"items": {"book": "left", "cup": "center"}, "person": False, "flicker": []}
      flicker에 넣은 물품은 프레임 절반에서만 보인다 (가림 흉내).
    """

    WIDTH = 600

    def __init__(self, scene=None, fail=False):
        self.scene = scene or {"items": {}, "person": False, "flicker": []}
        self.fail = fail

    def set_scene(self, items=None, person=False, flicker=None):
        self.scene = {"items": dict(items or {}), "person": person, "flicker": list(flicker or [])}

    def capture(self, n):
        if self.fail:
            return [], 0, False, {"capture_ms": None, "infer_ms": []}
        frames = []
        for i in range(n):
            dets = []
            for item, zone in self.scene["items"].items():
                if item in self.scene.get("flicker", []) and i % 2:
                    continue
                cx = ZONE_CX[zone] + random.randint(-30, 30)
                dets.append(Detection(item, round(random.uniform(0.6, 0.95), 2), (cx - 25, 150, cx + 25, 230)))
            if self.scene.get("person"):
                dets.append(Detection("person", 0.9, (250, 0, 450, 300)))
            frames.append(dets)
        return frames, self.WIDTH, True, {"capture_ms": 0.0, "infer_ms": [0.0] * n}

    def close(self):
        pass


assert set(ZONE_CX) == set(ZONES) and ITEMS  # 구역 이름이 config와 같아야 한다
