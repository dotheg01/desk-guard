"""YOLO11n 정밀도별(FP32·FP16·INT8) 지연·정확도 측정 — Jetson에서 실행.

준비 (Jetson):
    # 1) 엔진 만들기 (Ultralytics가 ONNX → TensorRT 빌드). INT8은 보정 이미지 폴더가 필요하다.
    python3 scripts/yolo_bench.py build --calib data/calib.yaml
    # 2) 측정: 라벨이 붙은 시험 이미지 폴더 (보정 이미지와 다른 장면이어야 한다)
    sudo nvpmodel -q; sudo jetson_clocks          # 전력 모드·클럭 고정 후 기록
    python3 scripts/yolo_bench.py bench --images data/test --labels data/test/labels.json

labels.json 형식: {"img001.jpg": {"book": "left", "cup": "center"}, ...}  (보이지 않는 물품은 적지 않음)
출력: results/yolo_bench.json — 정밀도별 평균·중앙값·p95 지연(ms), 물품·구역 정확도, 엔진 크기
"""
import argparse
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from desk_agent.config import ITEMS, VisionConfig  # noqa: E402
from desk_agent.judge import Detection, stabilize  # noqa: E402

VARIANTS = {"fp32": dict(half=False, int8=False), "fp16": dict(half=True, int8=False),
            "int8": dict(half=False, int8=True)}


def build(args):
    from ultralytics import YOLO
    for name, opt in VARIANTS.items():
        model = YOLO(args.weights)
        kw = dict(format="engine", imgsz=args.imgsz, device=0, **opt)
        if opt["int8"]:
            kw["data"] = args.calib  # INT8 보정용 데이터셋 yaml (최종 평가 이미지와 분리)
        path = model.export(**kw)
        target = os.path.join(args.outdir, f"yolo11n_{name}.engine")
        os.makedirs(args.outdir, exist_ok=True)
        os.replace(path, target)
        print(f"{name}: {target} ({os.path.getsize(target) / 1e6:.1f} MB)")


def bench(args):
    import cv2
    from ultralytics import YOLO
    labels = json.load(open(args.labels, encoding="utf-8"))
    images = sorted(labels)
    cfg = VisionConfig()
    out = {}
    for name in VARIANTS:
        path = os.path.join(args.outdir, f"yolo11n_{name}.engine")
        if not os.path.exists(path):
            print(f"{name}: 엔진 없음, 건너뜀")
            continue
        model = YOLO(path, task="detect")
        frame0 = cv2.imread(os.path.join(args.images, images[0]))
        for _ in range(args.warmup):
            model.predict(frame0, imgsz=args.imgsz, verbose=False)
        lat, item_ok, item_total, zone_ok, zone_total = [], 0, 0, 0, 0
        for img in images:
            frame = cv2.imread(os.path.join(args.images, img))
            for r in range(args.repeat):
                t0 = time.perf_counter()
                res = model.predict(frame, imgsz=args.imgsz, verbose=False)[0]
                lat.append((time.perf_counter() - t0) * 1000)
            dets = [Detection(model.names[int(c)], float(p), tuple(b))
                    for b, p, c in zip(res.boxes.xyxy.tolist(), res.boxes.conf.tolist(), res.boxes.cls.tolist())]
            single = VisionConfig(**{**cfg.__dict__, "frames": 1, "min_agree": 1})
            obs = stabilize([dets], frame.shape[1], single)
            truth = labels[img]
            for item in ITEMS:
                item_total += 1
                present = item in obs["items"]
                item_ok += present == (item in truth)
                if item in truth:
                    zone_total += 1
                    zone_ok += obs["items"].get(item) == truth[item]
        lat.sort()
        out[name] = {"mean_ms": round(statistics.mean(lat), 2), "median_ms": round(statistics.median(lat), 2),
                     "p95_ms": round(lat[int(len(lat) * 0.95) - 1], 2), "n": len(lat),
                     "presence_acc": round(item_ok / item_total, 3), "zone_acc": round(zone_ok / max(zone_total, 1), 3),
                     "engine_mb": round(os.path.getsize(path) / 1e6, 1)}
        print(name, out[name])
    os.makedirs("results", exist_ok=True)
    meta = {"imgsz": args.imgsz, "warmup": args.warmup, "repeat": args.repeat, "images": len(images),
            "note": "nvpmodel·jetson_clocks 상태, JetPack·TensorRT 버전을 README 측정 표에 함께 적는다"}
    json.dump({"meta": meta, "results": out}, open("results/yolo_bench.json", "w"), ensure_ascii=False, indent=1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["build", "bench"])
    p.add_argument("--weights", default="yolo11n.pt")
    p.add_argument("--calib", default="data/calib.yaml")
    p.add_argument("--images", default="data/test")
    p.add_argument("--labels", default="data/test/labels.json")
    p.add_argument("--outdir", default="models")
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--repeat", type=int, default=5)
    args = p.parse_args()
    build(args) if args.cmd == "build" else bench(args)


if __name__ == "__main__":
    main()
