from desk_agent.config import ImuConfig, LightConfig, VisionConfig
from desk_agent.judge import Detection, compare, expected_actions, judge, stabilize, zone_of
from desk_agent.sensors import ImuMonitor, LightMonitor

CFG = VisionConfig()
W = 600  # 화면 폭: 구역 경계 200, 400


def det(label, cx, conf=0.9):
    return Detection(label, conf, (cx - 20, 100, cx + 20, 160))


def frames(*dets, n=5):
    return [list(dets) for _ in range(n)]


def test_zone_of_and_margin():
    assert zone_of((80, 0, 120, 10), W, CFG) == "left"
    assert zone_of((280, 0, 320, 10), W, CFG) == "center"
    assert zone_of((480, 0, 520, 10), W, CFG) == "right"
    assert zone_of((190, 0, 210, 10), W, CFG) is None  # 경계 200 근처


def test_stabilize_basic():
    obs = stabilize(frames(det("book", 100), det("cup", 300)), W, CFG)
    assert obs["items"] == {"book": "left", "cup": "center"}
    assert obs["absent"] == ["bottle"]
    assert not obs["person"]


def test_stabilize_low_conf_is_absent():
    obs = stabilize(frames(det("book", 100, conf=0.2)), W, CFG)
    assert "book" in obs["absent"]


def test_class_conf_book_lower():
    obs = stabilize(frames(det("book", 100, conf=0.3), det("cup", 300, conf=0.3)), W, CFG)
    assert obs["items"] == {"book": "left"}  # 책만 0.25 기준, 컵은 0.40 기준
    assert "cup" in obs["absent"]


def test_stabilize_flicker_is_unstable():
    fr = [[det("cup", 300)], [det("cup", 300)], [det("cup", 300)], [], []]
    obs = stabilize(fr, W, CFG)
    assert obs["unstable"] == ["cup"]


def test_stabilize_person():
    obs = stabilize(frames(det("book", 100), det("person", 300)), W, CFG)
    assert obs["person"]


BASE = {"book": "left", "cup": "center", "bottle": "right"}


def observe(**items):
    return {"items": items, "absent": [i for i in BASE if i not in items], "unstable": [], "person": False}


def test_compare_missing_and_moved():
    cmp = compare(BASE, observe(cup="right", bottle="right"), {})
    assert cmp["missing"] == ["book"]
    assert cmp["moved"] == [{"item": "cup", "from": "center", "to": "right"}]


def test_permission_any_and_zones():
    obs = observe(book="center", cup="right", bottle="right")
    cmp = compare(BASE, obs, {"cup": "any", "book": ["left", "center"]})
    assert cmp["moved"] == []
    assert len(cmp["allowed_moves"]) == 2
    cmp = compare(BASE, observe(book="right", cup="center", bottle="right"), {"book": ["left", "center"]})
    assert cmp["moved"] == [{"item": "book", "from": "left", "to": "right"}]


def test_allowed_item_missing_is_still_missing():
    cmp = compare(BASE, observe(book="left", bottle="right"), {"cup": "any"})
    assert cmp["missing"] == ["cup"]


def test_judge_verdicts_and_actions():
    touch = [{"time": "14:02:11", "peak_g": 0.2}]
    # 데모 1: 책 누락 + 컵 이동, 흔들림 있음 → 노랑
    r = judge(BASE, observe(cup="right", bottle="right"), {}, touch, True, False)
    assert r["verdict"] == "missing_and_moved" and r["confidence"] == "confirmed"
    assert expected_actions(r) == {"led": "yellow", "flag": True, "alert": "warning"}
    # 데모 2: 같은 장면, 컵 허용 → 빨강
    r = judge(BASE, observe(cup="right", bottle="right"), {"cup": "any"}, touch, True, False)
    assert expected_actions(r)["led"] == "red"
    # 변화 없음 + 흔들림 → 초록 + info
    r = judge(BASE, observe(**BASE), {}, touch, True, False)
    assert r["verdict"] == "touched_no_change"
    assert expected_actions(r) == {"led": "green", "flag": False, "alert": "info"}
    # 이동만 → 파랑, 알림 없음, 카메라 단독
    r = judge(BASE, observe(book="left", cup="right", bottle="right"), {}, [], True, False)
    assert r["confidence"] == "camera_only"
    assert expected_actions(r) == {"led": "blue", "flag": True, "alert": None}


def test_judge_holds():
    assert judge(None, observe(), {}, [], True, False)["hold_reason"] == "no_baseline"
    assert judge(BASE, observe(**BASE), {}, [], True, True)["hold_reason"] == "too_dark"
    obs = observe(**BASE)
    obs["person"] = True
    r = judge(BASE, obs, {}, [], True, False)
    assert r["status"] == "hold" and expected_actions(r) == {"led": None, "flag": None, "alert": None}


def test_away_mode_alert_only():
    r = judge(BASE, observe(cup="center", bottle="right"), {}, [], True, False)
    assert expected_actions(r, mode="away", shock=True) == {"led": None, "flag": None, "alert": "warning"}


def test_light_hysteresis():
    m = LightMonitor(LightConfig(ema_alpha=1.0, dark_on=250, dark_off=320))
    assert m.update(200) is True
    assert m.update(300) is True   # 두 기준 사이 → 유지
    assert m.update(330) is False


def test_imu_touch_and_shock():
    shocks = []
    cfg = ImuConfig()
    small = 1.0 + (cfg.touch_on_g + cfg.shock_g) / 2   # 건드림이지만 큰 충격은 아님
    big = 1.0 + cfg.shock_g * 2
    m = ImuMonitor(cfg, on_shock=shocks.append, clock=lambda: 100.0)
    t = 0.0
    for _ in range(20):
        m.feed(0, 0, 1.0, t)
        t += 0.05
    for a in (1.0, small, small, 1.0, 1.0, 1.0):  # 작은 흔들림
        m.feed(0, 0, a, t)
        t += 0.05
    t += 2
    for a in (1.0, big, 1.0, 1.0):  # 큰 충격
        m.feed(0, 0, a, t)
        t += 0.05
    ev = m.events_since(0)
    assert len(ev) == 2 and ev[0]["peak_g"] < cfg.shock_g <= ev[1]["peak_g"]
    assert len(shocks) == 1


def test_ble_packet_decode():
    import struct
    from desk_agent.devices.imu_ble import decode_imu
    pkt = struct.pack("<H9h", 65535, 12, -30, 1003, 391, -4, -7, 178, -59, -386)
    assert len(pkt) == 20
    seq, accel = decode_imu(pkt)
    assert seq == 65535 and accel == (0.012, -0.03, 1.003)


def test_lens_blocked():
    import cv2
    import numpy as np
    from desk_agent.devices.camera import lens_blocked
    assert lens_blocked(cv2, np.full((480, 640, 3), 20, np.uint8))          # 어두운 화면
    assert lens_blocked(cv2, np.full((480, 640, 3), (60, 90, 140), np.uint8))  # 손바닥처럼 균일한 화면
    rng = np.random.default_rng(0)
    assert not lens_blocked(cv2, rng.integers(0, 255, (480, 640, 3), dtype=np.uint8))
