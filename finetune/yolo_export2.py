"""raw(어제, 손으로 든 카메라) + raw2(오늘, 고정 카메라) → desk_yolo2.
시험셋은 오늘 고정 구도 사진에서만 뽑는다 (시연 조건). 어제 시험셋 50장은 test_old로 따로 둔다."""
import json, os, random, shutil, glob
NAMES = ["book", "cup", "bottle", "person"]
root = "desk_yolo2"; shutil.rmtree(root, ignore_errors=True)
def put(split, img, lines):
    os.makedirs(f"{root}/images/{split}", exist_ok=True); os.makedirs(f"{root}/labels/{split}", exist_ok=True)
    shutil.copy(img, f"{root}/images/{split}/")
    open(f"{root}/labels/{split}/{os.path.basename(img)[:-4]}.txt", "w").write("\n".join(lines) + ("\n" if lines else ""))
def yolo_lines(labels):
    out = []
    for name, c, (x1, y1, x2, y2), src in labels:
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(640, x2), min(480, y2)
        out.append(f"{NAMES.index(name)} {(x1+x2)/1280:.6f} {(y1+y2)/960:.6f} {(x2-x1)/640:.6f} {(y2-y1)/480:.6f}")
    return out
# 어제 데이터: desk_yolo(검수된 시험셋 포함)를 그대로 가져온다
for split, dst in (("train", "train"), ("val", "val"), ("test", "test_old")):
    for img in glob.glob(f"desk_yolo/images/{split}/*.jpg"):
        lab = open(img.replace("/images/", "/labels/")[:-4] + ".txt").read().split("\n")
        put(dst, img, [l for l in lab if l])
# 오늘 데이터
L = json.load(open("labels_auto2.json"))
DROP = {"0001", "0202", "0203", "0204", "0205"}  # 카메라 설치 중 장면
keys = [k for k in sorted(L) if k[-8:-4] not in DROP]
blocks = [keys[i:i+10] for i in range(0, len(keys), 10)]
random.Random(1).shuffle(blocks)
n = len(blocks)
for i, b in enumerate(blocks):
    s = "test" if i < round(n*0.25) else "val" if i < round(n*0.35) else "train"
    for k in b: put(s, f"/home/claude/data2/dataset/raw2/{k}", yolo_lines(L[k]))
open(f"{root}/data.yaml", "w").write("path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
    "names:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(NAMES)))
for s in ("train", "val", "test", "test_old"): print(s, len(os.listdir(f"{root}/images/{s}")))
