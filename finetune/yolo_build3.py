"""흰 책상 새 배경 사진(raw3) 자동 라벨 + desk_yolo2와 합쳐 desk_yolo3 만들기 (2026-12-10).

    python3 finetune/yolo_build3.py --raw desk_raw3 --old desk_yolo2 --out desk_yolo3 --teacher yolo11x.pt

- 라벨 초안: yolo11x (책 ≥0.25, laptop ≥0.25도 책 후보, 컵·병·사람 ≥0.30). 시험셋은 사람이 사진으로 검수한다.
- 분리: 새 사진은 연속 10장 묶음 단위로 test_white 25% · val 10% · train 나머지 (비슷한 연속 장면이 섞이지 않게).
- 어제 데이터(desk_yolo2)의 train·val·test·test_old는 그대로 가져온다 → 같은 시험셋으로 v1·v2 비교 가능.
"""
import argparse
import glob
import json
import os
import random
import shutil

NAMES = ["book", "cup", "bottle", "person"]
TH = {"book": 0.25, "cup": 0.30, "bottle": 0.30, "person": 0.30}


def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x2 - x1) * max(0, y2 - y1)
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def autolabel(paths, teacher):
    from ultralytics import YOLO
    m = YOLO(teacher)
    out = {}
    for p in paths:
        r = m.predict(p, conf=0.2, verbose=False)[0]
        h, w = r.orig_shape
        preds = [(m.names[int(c)], float(s), [float(v) for v in b])
                 for c, s, b in zip(r.boxes.cls, r.boxes.conf, r.boxes.xyxy)]
        cand = [(n, c, b) for n, c, b in preds if n in TH and c >= TH[n]]
        cand += [("book", c, b) for n, c, b in preds if n == "laptop" and c >= 0.25]
        cand.sort(key=lambda t: -t[1])
        keep = []
        for n, c, b in cand:
            if any(iou(b, bb) > 0.6 and (mm == n or {mm, n} <= {"cup", "bottle", "book"}) for mm, _, bb in keep):
                continue
            keep.append((n, c, b))
        out[os.path.basename(p)] = {"w": w, "h": h, "boxes": [(n, round(c, 3), b) for n, c, b in keep]}
    return out


def put(root, split, img, lines):
    os.makedirs(f"{root}/images/{split}", exist_ok=True)
    os.makedirs(f"{root}/labels/{split}", exist_ok=True)
    shutil.copy(img, f"{root}/images/{split}/")
    stem = os.path.splitext(os.path.basename(img))[0]
    open(f"{root}/labels/{split}/{stem}.txt", "w").write("\n".join(lines) + ("\n" if lines else ""))


def yolo_lines(rec):
    w, h, out = rec["w"], rec["h"], []
    for name, _, (x1, y1, x2, y2) in rec["boxes"]:
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
        out.append(f"{NAMES.index(name)} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} {(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}")
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--raw", required=True)
    a.add_argument("--old", default="desk_yolo2")
    a.add_argument("--out", default="desk_yolo3")
    a.add_argument("--teacher", default="yolo11x.pt")
    a.add_argument("--labels", default="labels_auto3.json", help="있으면 다시 추론하지 않고 이 라벨을 쓴다 (검수 반영)")
    a.add_argument("--drop", nargs="*", default=[], help="뺄 사진 이름 (카메라 설치 중·흔들림)")
    args = a.parse_args()

    paths = sorted(glob.glob(os.path.join(args.raw, "*.jpg")))
    if os.path.exists(args.labels):
        L = json.load(open(args.labels))
    else:
        L = autolabel(paths, args.teacher)
        json.dump(L, open(args.labels, "w"), ensure_ascii=False, indent=0)
    shutil.rmtree(args.out, ignore_errors=True)
    for split in ("train", "val", "test", "test_old"):
        for img in glob.glob(f"{args.old}/images/{split}/*.jpg"):
            lab = open(img.replace("/images/", "/labels/")[:-4] + ".txt").read().split("\n")
            put(args.out, split, img, [l for l in lab if l])
    keys = [k for k in sorted(L) if k not in set(args.drop)]
    blocks = [keys[i:i + 10] for i in range(0, len(keys), 10)]
    random.Random(2).shuffle(blocks)
    n = len(blocks)
    for i, b in enumerate(blocks):
        s = "test_white" if i < round(n * 0.25) else "val" if i < round(n * 0.35) else "train"
        for k in b:
            put(args.out, s, os.path.join(args.raw, k), yolo_lines(L[k]))
    open(f"{args.out}/data.yaml", "w").write("path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
                                            "names:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(NAMES)))
    for s in sorted(os.listdir(f"{args.out}/images")):
        print(s, len(os.listdir(f"{args.out}/images/{s}")))


if __name__ == "__main__":
    main()
