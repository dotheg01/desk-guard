"""판정 로직 (순수 함수, 하드웨어 없이 테스트 가능).

흐름
    여러 프레임의 YOLO 검출 → stabilize() → 물품별 확정 위치 / 불안정
    기준 상태 + 확정 위치 + 허용 정책 → compare() → 누락·이동·신규
    비교 결과 + IMU 건드림 + 조도 → judge() → 검사 결과 (LLM에 돌려줄 관측 사실)
    검사 결과 → expected_actions() → Guardrails가 쓰는 '정책상 허용 액션'
"""
from collections import Counter
from dataclasses import dataclass

from .config import ITEMS, ZONES, VisionConfig


@dataclass
class Detection:
    label: str
    conf: float
    box: tuple  # (x1, y1, x2, y2) 픽셀


# ---------------- 구역 배정 ----------------
def zone_of(box, frame_width, cfg: VisionConfig):
    """검출 상자 중심의 가로 위치로 구역을 정한다. 경계 ± margin 안이면 None(미확정)."""
    cx = (box[0] + box[2]) / 2 / frame_width
    b1, b2 = cfg.zone_bounds
    m = cfg.boundary_margin
    if abs(cx - b1) < m or abs(cx - b2) < m:
        return None
    if cx < b1:
        return "left"
    if cx < b2:
        return "center"
    return "right"


# ---------------- 여러 프레임 안정화 ----------------
def stabilize(frames, frame_width, cfg: VisionConfig):
    """frames: 프레임마다 Detection 리스트.

    반환: {"items": {item: zone}, "absent": [item], "unstable": [item], "person": bool}
      - 물품마다 신뢰도가 가장 높은 검출 하나만 본다 (종류별 1개 가정).
      - k(min_agree)개 이상 프레임에서 같은 구역 → 그 구역으로 확정.
      - k개 이상 프레임에서 안 보임 → 없음(absent).
      - 그 밖(가림, 경계 흔들림) → 불안정.
    """
    n, k = len(frames), cfg.min_agree
    zones_seen = {item: [] for item in ITEMS}
    person_frames = 0
    for dets in frames:
        best = {}
        for d in dets:
            if d.conf < cfg.threshold(d.label):
                continue
            if d.label == cfg.person_label:
                person_frames += 1 if "person" not in best else 0
                best["person"] = d
                continue
            if d.label in ITEMS and (d.label not in best or d.conf > best[d.label].conf):
                best[d.label] = d
        for item in ITEMS:
            zones_seen[item].append(zone_of(best[item].box, frame_width, cfg) if item in best else "absent")

    items, absent, unstable = {}, [], []
    for item, seen in zones_seen.items():
        value, count = Counter(seen).most_common(1)[0]
        if count >= k and value is not None:
            if value == "absent":
                absent.append(item)
            else:
                items[item] = value
        elif seen.count("absent") == n:
            absent.append(item)
        else:
            unstable.append(item)
    return {"items": items, "absent": absent, "unstable": unstable, "person": person_frames > 0}


# ---------------- 기준과 비교 ----------------
def compare(baseline, observed, permissions):
    """baseline: {item: zone}, observed: stabilize() 결과, permissions: {item: [허용 구역] 또는 "any"}.

    허용 정책은 '이동'에만 적용한다. 허용된 물건이라도 보이지 않으면 누락이다.
    """
    missing, moved, allowed_moves, unstable = [], [], [], []
    for item, base_zone in baseline.items():
        if item in observed["unstable"]:
            unstable.append(item)
        elif item in observed["absent"]:
            missing.append(item)
        else:
            now = observed["items"][item]
            if now != base_zone:
                move = {"item": item, "from": base_zone, "to": now}
                rule = permissions.get(item)
                if rule == "any" or (isinstance(rule, list) and now in rule):
                    allowed_moves.append(move)
                else:
                    moved.append(move)
    new = sorted(i for i in observed["items"] if i not in baseline)
    return {"missing": missing, "moved": moved, "allowed_moves": allowed_moves,
            "new": new, "unstable": unstable}


# ---------------- 최종 판정 ----------------
VERDICT_COLOR = {"no_change": "green", "touched_no_change": "green", "moved_only": "blue",
                 "missing_only": "red", "missing_and_moved": "yellow"}


def verdict_of(cmp, touched):
    if cmp["missing"] and cmp["moved"]:
        return "missing_and_moved"
    if cmp["missing"]:
        return "missing_only"
    if cmp["moved"]:
        return "moved_only"
    return "touched_no_change" if touched else "no_change"


def hold_reason(baseline, observed, cmp, light_dark, frame_ok):
    """판정 보류 사유. 없으면 None."""
    if not baseline:
        return "no_baseline"
    if not frame_ok:
        return "camera_error"
    if light_dark:
        return "too_dark"
    if observed["person"]:
        return "person_in_view"
    if cmp["unstable"]:
        return "unstable_detection"
    return None


def judge(baseline, observed, permissions, touch_events, imu_ok, light_dark, frame_ok=True):
    """관측 사실을 만든다. confidence: confirmed(카메라+IMU) / camera_only."""
    cmp = compare(baseline or {}, observed, permissions) if baseline and frame_ok else \
        {"missing": [], "moved": [], "allowed_moves": [], "new": [], "unstable": []}
    reason = hold_reason(baseline, observed, cmp, light_dark, frame_ok)
    touched = bool(touch_events)
    result = {
        "status": "hold" if reason else "ok",
        "hold_reason": reason,
        "missing": cmp["missing"],
        "moved": cmp["moved"],
        "allowed_moves": cmp["allowed_moves"],
        "new": cmp["new"],
        "touch_events": touch_events,
        "imu": "ok" if imu_ok else "unavailable",
    }
    if reason:
        result["verdict"] = None
        result["confidence"] = None
        return result
    result["verdict"] = verdict_of(cmp, touched)
    changed = bool(cmp["missing"] or cmp["moved"])
    result["confidence"] = "confirmed" if (changed and touched) else ("camera_only" if changed else None)
    return result


# ---------------- 정책상 기대 액션 ----------------
def expected_actions(result, mode="present", shock=False):
    """검사 결과에 대해 정책표(기획안 '상황별 액션 조합')가 허용하는 액션.

    반환: {"led": 색 또는 None(유지), "flag": True/False/None(유지), "alert": "info"/"warning"/None}
    mode="away"(자리 비움 중 충격 검사)이면 LED·깃발은 유지하고 알림만 보낸다.
    """
    if result["status"] != "ok":
        return {"led": None, "flag": None, "alert": None}
    v = result["verdict"]
    alert = "warning" if v in ("missing_only", "missing_and_moved") else \
        ("info" if v == "touched_no_change" else None)
    if mode == "away":
        return {"led": None, "flag": None, "alert": "warning" if (shock or alert == "warning") else alert}
    return {"led": VERDICT_COLOR[v], "flag": v in ("moved_only", "missing_only", "missing_and_moved"),
            "alert": alert}
