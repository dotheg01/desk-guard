"""지금 카메라 화면에서 물품별 YOLO 점수가 얼마나 흔들리는지 잰다 (사진 저장·학습 없이 원인 확인용).

    python3 scripts/conf_probe.py --models models/desk_yolo11n_fp16.engine models/desk_yolo11n.pt yolo11n.pt
    python3 scripts/conf_probe.py --models models/desk_yolo11n.pt --imgsz 640 800

물품마다 프레임별 최고 점수의 최소·중앙값·최대와, 판정 기준(config) 이상인 프레임 비율을 출력한다.
비율이 80% 이상(5장 중 4장)이어야 위치가 확정된다. 결과는 results/conf_probe_<시각>.json
"""
import argparse
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from desk_agent.config import ITEMS, Config  # noqa: E402

LABELS = list(ITEMS) + ["person"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--models", nargs="+", default=["models/desk_yolo11n_fp16.engine"])
    p.add_argument("--imgsz", nargs="+", type=int, default=[640])
    p.add_argument("--frames", type=int, default=40)
    p.add_argument("--camera", type=int, default=0)
    a = p.parse_args()

    import cv2
    from ultralytics import YOLO
    vc = Config().vision
    cap = cv2.VideoCapture(a.camera)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    frames = []
    for _ in range(10):
        cap.grab()
    for _ in range(a.frames):  # 약 2초 간격 없이 연속으로 찍는다 (실제 검사와 같은 조건)
        ok, f = cap.read()
        if ok:
            frames.append(f)
    cap.release()
    print(f"프레임 {len(frames)}장. 물건을 움직이지 말고 기다린다.\n")
    out = {"time": time.strftime("%m%d_%H%M%S"), "frames": len(frames), "results": []}
    for mp in a.models:
        for sz in a.imgsz:
            if mp.endswith(".engine") and sz != 640:
                continue  # 엔진은 만든 크기(640)로만 돈다
            m = YOLO(mp, task="detect")
            best = {k: [] for k in LABELS}
            for f in frames:
                r = m.predict(f, imgsz=sz, conf=0.05, verbose=False)[0]
                top = {}
                for c, s in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist()):
                    name = m.names[int(c)]
                    if name in best:
                        top[name] = max(top.get(name, 0.0), s)
                for k in LABELS:
                    best[k].append(top.get(k, 0.0))
            row = {"model": mp, "imgsz": sz, "items": {}}
            print(f"== {mp}  imgsz {sz}")
            for k in LABELS:
                v = best[k]
                th = vc.threshold(k)
                ratio = sum(x >= th for x in v) / len(v)
                row["items"][k] = {"min": round(min(v), 3), "median": round(statistics.median(v), 3),
                                   "max": round(max(v), 3), "threshold": th, "pass_ratio": round(ratio, 3)}
                flag = "OK" if ratio >= 0.8 else ("없음" if max(v) < 0.05 else "흔들림")
                print(f"   {k:7s} 최소 {min(v):.2f}  중앙 {statistics.median(v):.2f}  최대 {max(v):.2f}"
                      f"  기준 {th:.2f} 이상 {ratio*100:5.1f}%  {flag}")
            out["results"].append(row)
            print()
    os.makedirs("results", exist_ok=True)
    path = f"results/conf_probe_{out['time']}.json"
    json.dump(out, open(path, "w"), ensure_ascii=False, indent=1)
    print("저장:", path)


if __name__ == "__main__":
    main()
