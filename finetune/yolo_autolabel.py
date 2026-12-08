import json, cv2, numpy as np
P = json.load(open("preds_x.json"))
TH = {"cup": 0.30, "bottle": 0.30, "person": 0.30}
def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1]); x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x2 - x1) * max(0, y2 - y1)
    return i / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - i + 1e-9)
def inside(a, b):  # fraction of a inside b
    x1, y1 = max(a[0], b[0]), max(a[1], b[1]); x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0, x2-x1)*max(0, y2-y1) / ((a[2]-a[0])*(a[3]-a[1]) + 1e-9)
def white_regions(k, others):
    im = cv2.imread('/home/claude/data_in/dataset/raw/' + k)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 1] < 70) & (hsv[..., 2] > 135)).astype(np.uint8) * 255
    blue = ((hsv[..., 0] > 95) & (hsv[..., 0] < 130) & (hsv[..., 1] > 70)).astype(np.uint8)
    for b in others:  # 컵·병 영역은 지운다
        x1, y1, x2, y2 = map(int, b); mask[max(0,y1-5):y2+5, max(0,x1-5):x2+5] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 5000 or a / (w * h) < 0.55 or w > 400 or h > 400 or min(w, h) < 50: continue
        comp = (lab == i).astype(np.uint8)
        ring = cv2.dilate(comp, np.ones((25, 25), np.uint8)) - comp
        if blue[ring > 0].mean() < 0.30: continue   # 책상(파란색) 위에 놓인 흰 사각형만
        g = cv2.cvtColor(im[y:y+h, x:x+w], cv2.COLOR_BGR2GRAY)
        if cv2.Canny(g, 60, 150).mean() / 255 < 0.05 or hsv[y:y+h, x:x+w, 2].mean() < 165: continue  # 빛 반사(무늬 없음) 제외
        out.append([float(x), float(y), float(x + w), float(y + h)])
    return out
L = {}
for k, preds in P.items():
    keep = [(n, c, b) for n, c, b in preds if n in TH and c >= TH[n]]
    # 병이 컵으로도 잡힌 경우: 같은 자리에 둘 다 있으면 점수 높은 쪽만
    keep.sort(key=lambda t: -t[1]); dedup = []
    for n, c, b in keep:
        if n in ("cup", "bottle") and any(m in ("cup", "bottle") and iou(b, bb) > 0.6 for m, _, bb in dedup): continue
        dedup.append((n, c, b))
    others = [b for n, c, b in dedup if n in ("cup", "bottle")]
    books = [(c, b, "yolo") for n, c, b in preds if (n == "book" and c >= 0.10) or (n == "laptop" and c >= 0.20)]
    books = [t for t in books if not any(inside(t[1], o) > 0.5 for o in others)]
    def ok_size(b):
        w, h = b[2] - b[0], b[3] - b[1]
        return w * h <= 0.30 * 640 * 480 and min(w, h) >= 45
    books = [t for t in books if ok_size(t[1])]
    books.sort(key=lambda t: -t[0]); bsel = []
    for t in books:
        if not any(iou(t[1], s[1]) > 0.3 for s in bsel): bsel.append(t)
    for w in white_regions(k, others):
        if not any(iou(w, s[1]) > 0.2 or inside(w, s[1]) > 0.5 for s in bsel): bsel.append((0.0, w, "white"))
    L[k] = [(n, round(c, 3), b, "yolo") for n, c, b in dedup] + [("book", round(c, 3), b, src) for c, b, src in bsel]
json.dump(L, open("labels_auto.json", "w"))
import collections
cnt = collections.Counter(n for v in L.values() for n, *_ in v); src = collections.Counter(s for v in L.values() for n, c, b, s in v if n == "book")
print(cnt, src, "images w/o book:", sum(1 for v in L.values() if not any(t[0]=="book" for t in v)))
