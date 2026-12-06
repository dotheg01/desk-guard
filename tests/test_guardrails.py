import time

import pytest

from desk_agent.config import Config
from desk_agent.devices.camera import FakeCamera
from desk_agent.devices.notifier import FakeNotifier
from desk_agent.devices.uno import FakeUno
from desk_agent.executor import DeskTools
from desk_agent.mock_llm import mock_llm
from desk_agent.scenario import run
from desk_agent.sensors import ImuMonitor
from desk_agent.store import StateStore

BASE = {"book": "left", "cup": "center", "bottle": "right"}


@pytest.fixture
def rig(tmp_path):
    cfg = Config()
    imu = ImuMonitor(cfg.imu)
    now = time.time()
    for i in range(20):
        imu.feed(0, 0, 1.0, now + i * 0.01)
    uno = FakeUno(verbose=False)
    cam = FakeCamera()
    tools = DeskTools(cfg, StateStore(str(tmp_path / "s.json")), cam, uno, imu, FakeNotifier(verbose=False))
    cam.set_scene(BASE)
    tools.begin_request("t1", "event")
    assert tools.run("save_baseline", {})["ok"]
    tools.store.data.update(mode="present")
    return tools, cam, uno


def test_action_before_inspection_is_blocked(rig):
    tools, _, uno = rig
    tools.begin_request("t2", "user")
    assert "error" in tools.run("set_led", {"color": "red"})
    assert uno.led == "off"
    assert "error" not in tools.run("set_led", {"color": "off"})  # 끄기는 언제나 허용


def test_wrong_color_is_blocked(rig):
    tools, cam, uno = rig
    tools.begin_request("t3", "user")
    cam.set_scene({"cup": "center", "bottle": "right"})  # 책 누락 → red
    r = tools.run("inspect_desk", {})
    assert r["verdict"] == "missing_only"
    assert "error" in tools.run("set_led", {"color": "green"})
    assert tools.run("set_led", {"color": "red"})["ok"] and uno.led == "red"
    assert tools.missing_actions() == ["set_flag(True)", "send_alert(warning)"]


def test_hold_blocks_actions(rig):
    tools, cam, _ = rig
    tools.begin_request("t4", "user")
    cam.set_scene(BASE, person=True)
    assert tools.run("inspect_desk", {})["status"] == "hold"
    assert "error" in tools.run("set_flag", {"up": True})
    assert "error" in tools.run("send_alert", {"level": "warning", "message": "x"})


def test_bad_arguments(rig):
    tools, _, _ = rig
    assert "error" in tools.run("set_move_permission", {"item": "chair", "allowed": True})
    assert "error" in tools.run("set_move_permission", {"item": "cup", "allowed": True, "zones": ["top"]})
    assert "error" in tools.run("set_led", {"colour": "red"})
    assert "error" in tools.run("format_disk", {})
    assert "error" in tools.run("set_led", "INVALID")
    r = tools.run("set_move_permission", {"item": "book", "allowed": True, "zones": ["center", "left"]})
    assert r["permissions"]["book"] == ["left", "center"]


def test_device_timeout_reported(rig):
    tools, cam, uno = rig
    tools.begin_request("t5", "user")
    cam.set_scene(BASE)
    tools.run("inspect_desk", {})
    uno.drop_next = 2  # 첫 시도 + 재전송 모두 무응답
    r = tools.run("set_led", {"color": "green"})
    assert r["ok"] is False and r["error"] == "장치 무응답" and r["attempts"] == 2


def test_baseline_overwrite_needs_confirm(rig):
    tools, cam, _ = rig
    tools.confirm = lambda q: False
    tools.begin_request("t6", "user")
    cam.set_scene({"cup": "left"})
    assert "error" in tools.run("save_baseline", {})
    assert tools.store["baseline"] == BASE


def test_demo_scenarios_with_mock_llm():
    passed, rows = run(mock_llm, verbose=False)
    assert passed == len(rows), rows
