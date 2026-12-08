"""자동 라벨(labels_auto.json) → YOLO 데이터셋 폴더 + 검수 목록."""
import json, os, random, shutil, zipfile
L = json.load(open("labels_auto.json"))
NAMES = ["book", "cup", "bottle", "person"]
DROP = {"0001", "0002", "0005", "0013", "0098", "0112", "0177", "0178", "0179"}  # 책상이 안 보이는 준비 장면
keys = [k for k in sorted(L) if k[-8:-4] not in DROP]
# 연속 프레임은 거의 같아서 10장 묶음 단위로 나눈다 (시험셋에 비슷한 사진이 새지 않게)
blocks = [keys[i:i + 10] for i in range(0, len(keys), 10)]
random.Random(0).shuffle(blocks)
n = len(blocks); split = {}
for i, b in enumerate(blocks):
    s = "test" if i < round(n * 0.2) else "val" if i < round(n * 0.3) else "train"
    for k in b: split[k] = s
root = "desk_yolo"; shutil.rmtree(root, ignore_errors=True)
review = []
for k in keys:
    s = split[k]
    os.makedirs(f"{root}/images/{s}", exist_ok=True); os.makedirs(f"{root}/labels/{s}", exist_ok=True)
    shutil.copy(f"/home/claude/data_in/dataset/raw/{k}", f"{root}/images/{s}/{k}")
    lines = []
    for name, c, (x1, y1, x2, y2), src in L[k]:
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(640, x2), min(480, y2)
        lines.append(f"{NAMES.index(name)} {(x1+x2)/1280:.6f} {(y1+y2)/960:.6f} {(x2-x1)/640:.6f} {(y2-y1)/480:.6f}")
        if src == "white" or (name == "book" and c < 0.3) or c < 0.5: review.append((s, k, name, src, c))
    open(f"{root}/labels/{s}/{k[:-4]}.txt", "w").write("\n".join(lines) + ("\n" if lines else ""))
open(f"{root}/data.yaml", "w").write(
    "path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
    "names:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(NAMES)))
import collections
print(collections.Counter(split.values()))
with zipfile.ZipFile("desk_yolo.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for dp, _, fs in os.walk(root):
        for f in fs: z.write(os.path.join(dp, f))
print(os.path.getsize("desk_yolo.zip") // 1024, "KB")
