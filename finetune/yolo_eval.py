"""책상 시험셋으로 YOLO 모델 비교 (기본 COCO 모델 vs 파인튜닝 모델).

모델의 클래스 이름이 book/cup/bottle/person 이면 같은 물품으로 본다 (COCO 모델도 이름이 같다).
지표:
  AP50      : IoU 0.5 기준 평균 정밀도 (conf 0.001부터 전 구간)
  P / R @0.4: 우리 시스템이 실제로 쓰는 기준(conf 0.40, desk_agent/config.py)에서의 정밀도·재현율

실행:  python3 finetune/yolo_eval.py --data desk_yolo --models yolo11n.pt runs/desk/weights/best.pt
       (--split test 기본, 결과는 results/yolo_eval_<시각>.json)
"""
import argparse
import glob
import json
import os
import time

import numpy as np

NAMES = ["book", "cup", "bottle", "person"]
CONF_SYSTEM = 0.40


def load_gt(label_path):
    boxes = []
    if os.path.exists(label_path):
        for line in open(label_path):
            p = line.split()
            if len(p) != 5:
                continue
            c, x, y, w, h = int(p[0]), *map(float, p[1:])
            boxes.append((c, (x - w / 2) * 640, (y - h / 2) * 480, (x + w / 2) * 640, (y + h / 2) * 480))
    return boxes


def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x2 - x1) * max(0, y2 - y1)
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def match(preds, gts, thr=0.5):
    """preds: [(cls, conf, box)] gts: [(cls, box)] → 각 예측이 맞았는지 (conf 높은 순 greedy)."""
    used, tp = set(), []
    for c, conf, b in sorted(preds, key=lambda t: -t[1]):
        best, bi = 0, -1
        for i, (gc, gb) in enumerate(gts):
            if gc == c and i not in used:
                v = iou(b, gb)
                if v > best:
                    best, bi = v, i
        if best >= thr:
            used.add(bi)
            tp.append((c, conf, 1))
        else:
            tp.append((c, conf, 0))
    return tp


def ap(tp_conf, n_gt):
    if n_gt == 0:
        return float("nan")
    if not tp_conf:
        return 0.0
    tp_conf = sorted(tp_conf, key=lambda t: -t[0])
    tps = np.cumsum([t for _, t in tp_conf])
    fps = np.cumsum([1 - t for _, t in tp_conf])
    rec = tps / n_gt
    prec = tps / np.maximum(tps + fps, 1e-9)
    mrec = np.concatenate(([0.0], rec, [1.0]))
    mpre = np.concatenate(([1.0], prec, [0.0]))
    mpre = np.flip(np.maximum.accumulate(np.flip(mpre)))
    x = np.linspace(0, 1, 101)  # COCO식 101점 보간
    return float(np.trapezoid(np.interp(x, mrec, mpre), x) if hasattr(np, "trapezoid") else np.trapz(np.interp(x, mrec, mpre), x))


def evaluate(model_path, images, label_dir, device=None):
    from ultralytics import YOLO
    m = YOLO(model_path, task="detect")
    name_to_ours = {i: NAMES.index(n) for i, n in m.names.items() if n in NAMES}
    per = {c: {"tp": [], "n_gt": 0, "tp40": 0, "fp40": 0} for c in range(len(NAMES))}
    times = []
    for f in images:
        gts = [(c, b) for c, *b in load_gt(os.path.join(label_dir, os.path.basename(f)[:-4] + ".txt"))]
        t0 = time.time()
        r = m(f, conf=0.001, verbose=False, **({"device": device} if device is not None else {}))[0]
        times.append((time.time() - t0) * 1000)
        preds = [(name_to_ours[int(c)], float(s), [float(v) for v in b])
                 for c, s, b in zip(r.boxes.cls, r.boxes.conf, r.boxes.xyxy) if int(c) in name_to_ours]
        for c, _ in gts:
            per[c]["n_gt"] += 1
        for c, conf, hit in match(preds, gts):
            per[c]["tp"].append((conf, hit))
        for c, conf, hit in match([p for p in preds if p[1] >= CONF_SYSTEM], gts):
            per[c]["tp40" if hit else "fp40"] += 1
    out = {}
    for c, d in per.items():
        n = d["n_gt"]
        out[NAMES[c]] = {
            "n_gt": n,
            "AP50": round(ap(d["tp"], n), 3),
            "P@0.4": round(d["tp40"] / max(d["tp40"] + d["fp40"], 1), 3),
            "R@0.4": round(d["tp40"] / max(n, 1), 3),
        }
    items = [v["AP50"] for k, v in out.items() if k != "person" and v["n_gt"]]
    return {"model": model_path, "per_class": out, "mAP50_items": round(float(np.mean(items)), 3),
            "infer_ms_median": round(float(np.median(times)), 1), "n_images": len(images)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="desk_yolo")
    p.add_argument("--split", default="test")
    p.add_argument("--models", nargs="+", default=["yolo11n.pt"])
    p.add_argument("--device", default=None, help="cpu 또는 0 (GPU). 비우면 자동 (.engine은 항상 GPU)")
    a = p.parse_args()
    images = sorted(glob.glob(os.path.join(a.data, "images", a.split, "*.jpg")))
    label_dir = os.path.join(a.data, "labels", a.split)
    res = {"split": a.split, "conf_system": CONF_SYSTEM, "results": []}
    for mp in a.models:
        r = evaluate(mp, images, label_dir, a.device)
        r["device"] = a.device or "auto"
        res["results"].append(r)
        print(f"\n== {mp} [{r['device']}]  (이미지 {r['n_images']}장, 추론 중앙값 {r['infer_ms_median']} ms)")
        print(f"   물품 mAP50 {r['mAP50_items']}")
        for k, v in r["per_class"].items():
            print(f"   {k:7s} n={v['n_gt']:3d}  AP50 {v['AP50']:.3f}  P@0.4 {v['P@0.4']:.3f}  R@0.4 {v['R@0.4']:.3f}")
    os.makedirs("results", exist_ok=True)
    path = f"results/yolo_eval_{time.strftime('%m%d_%H%M%S')}.json"
    json.dump(res, open(path, "w"), ensure_ascii=False, indent=1)
    print("\n저장:", path)


if __name__ == "__main__":
    main()
