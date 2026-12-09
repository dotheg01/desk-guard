import json
P = json.load(open("preds_x2.json"))
TH = {"book": 0.25, "cup": 0.30, "bottle": 0.30, "person": 0.30}
def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1]); x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x2-x1)*max(0, y2-y1); return i/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-i+1e-9)
L = {}
for k, preds in P.items():
    cand = [(n, c, b) for n, c, b in preds if n in TH and c >= TH[n]]
    # laptop(≥0.25)은 책 후보로 (같은 자리에 책이 없을 때)
    cand += [("book", c, b) for n, c, b in preds if n == "laptop" and c >= 0.25]
    cand.sort(key=lambda t: -t[1]); keep = []
    for n, c, b in cand:
        if any(iou(b, bb) > 0.6 and (m == n or {m, n} <= {"cup", "bottle", "book"}) for m, _, bb in keep): continue
        keep.append((n, c, b))
    L[k] = [(n, round(c, 3), b, "yolo") for n, c, b in keep]
json.dump(L, open("labels_auto2.json", "w"))
