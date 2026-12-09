"""도구 실행기 = Guardrails.

LLM이 고른 함수 호출은 '제안'으로만 다룬다 (13주차 원칙). 실행 직전에 사람이 작성한 코드가
이름·인자·범위를 검사하고, 액션(LED·깃발·알림)은 이번 요청의 유효한 검사 결과와
정책표(judge.expected_actions)가 허용하는 것만 실행한다. 막힌 호출은 {"error": ...}로 돌려주고
blocked 기록을 남긴다 (차단 건수 = 성능 지표).
"""
import time

from .config import COLORS, ITEMS, ZONES, Config
from .judge import expected_actions, judge, stabilize
from .sensors import LightMonitor, format_events
from .tools import TOOL_NAMES


class DeskTools:
    def __init__(self, cfg: Config, store, camera, uno, imu_monitor, notifier, confirm=None):
        self.cfg = cfg
        self.store = store
        self.camera = camera
        self.uno = uno
        self.imu = imu_monitor
        self.notifier = notifier
        self.light = LightMonitor(cfg.light)
        self.confirm = confirm or (lambda question: True)  # HITL: 기준 덮어쓰기 확인
        self.ctx = {}
        self.begin_request("init", "system")

    # ---------------- 요청 단위 문맥 ----------------
    def begin_request(self, request_id, source, shock=False):
        """source: user(터미널) / mqtt(휴대폰) / event(버튼·충격). shock: 큰 충격으로 시작된 요청."""
        self.ctx = {"request_id": request_id, "source": source, "shock": shock,
                    "inspection": None, "expected": None, "calls": [], "timing": {}}

    def functions(self):
        return {name: getattr(self, name) for name in TOOL_NAMES}

    def run(self, name, arguments):
        """tool_call 하나를 검사·실행한다. 반환값은 LLM에 그대로 돌아간다."""
        t0 = time.perf_counter()
        if name not in TOOL_NAMES:
            result = {"error": f"알 수 없는 도구: {name}"}
        elif not isinstance(arguments, dict):
            result = {"error": "arguments가 올바른 JSON 객체가 아님"}
        else:
            try:
                result = getattr(self, name)(**arguments)
            except TypeError as e:  # 빠진 인자, 모르는 인자
                result = {"error": f"인자 오류: {e}"}
        self.ctx["calls"].append({"name": name, "arguments": arguments, "result": result,
                                  "blocked": "error" in result,
                                  "ms": round((time.perf_counter() - t0) * 1000, 1)})
        return result

    # ---------------- 인식 ----------------
    def _observe(self):
        v = self.cfg.vision
        frames, width, ok, timing = self.camera.capture(v.frames)
        self.ctx["timing"].setdefault("vision", []).append(timing)
        obs = stabilize(frames, width, v) if ok else {"items": {}, "absent": [], "unstable": [], "person": False}
        return obs, ok

    def _light(self):
        """검사할 때마다 조도를 몇 번 읽어 EMA를 현재 값 쪽으로 따라잡게 한다 (한 번만 읽으면 EMA가 늦다)."""
        dark, raw = False, None
        for _ in range(self.cfg.light.samples):
            value = self.uno.read_light(self.cfg.actuator.ack_timeout_s)
            if value is None:
                continue  # 조도 값을 못 읽으면 조명 조건은 판단하지 않는다
            raw, dark = value, self.light.update(value)
        return raw, dark

    def save_baseline(self):
        obs, ok = self._observe()
        # 자리 비움 버튼은 다시 누르기 번거로우니, 검출이 잠깐 흔들렸으면 두 번까지 다시 찍는다
        # (12-09 실물 시험: 책 검출이 흔들려 첫 버튼이 저장되지 않았는데 답변은 '시작했어요'였음)
        if self.ctx["source"] == "event":
            for _ in range(2):
                if not (ok and obs["unstable"]):
                    break
                time.sleep(0.5)
                obs, ok = self._observe()
        if not ok:
            return {"error": "카메라 프레임을 얻지 못해 기존 기준을 유지함"}
        if obs["person"]:
            return {"error": "사람·손이 보여 기준을 저장하지 않음. 책상에서 손을 뗀 뒤 다시 요청"}
        if obs["unstable"]:
            return {"error": f"검출이 불안정해 저장하지 않음: {obs['unstable']}"}
        if not obs["items"]:
            return {"error": "감시할 물품(책·컵·병)이 보이지 않아 기존 기준을 유지함"}
        if self.store["baseline"] and self.ctx["source"] in ("user", "mqtt"):
            if not self.confirm(f"기존 기준 {self.store['baseline']}을 {obs['items']}로 바꿀까요?"):
                return {"error": "사용자가 기준 덮어쓰기를 취소함"}
        now = time.time()
        self.store.data.update({"baseline": obs["items"], "baseline_saved_at": now})
        if self.ctx["source"] == "event":
            self.store.data.update({"mode": "away", "away_since": now, "returned_at": None})
        self.store.save()
        if self.imu and self.ctx["source"] == "event":
            self.imu.clear()
        return {"ok": True, "baseline": obs["items"], "mode": self.store["mode"]}

    def _away_touches(self):
        """자리를 비운 동안(away_since ~ returned_at)의 건드림만 센다. 사용자가 앉아 있을 때 책상을
        만지는 것은 '건드림'이 아니다. 자리 비움 기록이 없으면 빈 목록."""
        start = self.store["away_since"]
        if not (self.imu and start):
            return []
        end = self.store.data.get("returned_at") or time.time()
        return [e for e in self.imu.events_since(start) if e["t"] <= end]

    def inspect_desk(self):
        light_raw, dark = self._light()
        obs, ok = self._observe()
        touches = self._away_touches()
        imu_ok = bool(self.imu and self.imu.ok())
        args = (self.store["baseline"], obs, self.store["permissions"], format_events(touches), imu_ok, dark, ok)
        result = judge(*args)
        # IMU 근거 없이 변화가 보이면 다시 찍어 확인한다 (카메라 오검출 방지)
        if result["status"] == "ok" and result["confidence"] == "camera_only":
            for _ in range(self.cfg.vision.recheck_rounds):
                obs2, ok2 = self._observe()
                again = judge(self.store["baseline"], obs2, self.store["permissions"], [], imu_ok, dark, ok2)
                if again["verdict"] != result["verdict"] or again["missing"] != result["missing"] \
                        or again["moved"] != result["moved"]:
                    result.update(status="hold", hold_reason="inconsistent_detection", verdict=None,
                                  confidence=None)
                    break
        mode = self.store["mode"]
        result.update(request_id=self.ctx["request_id"], mode=mode, light=light_raw,
                      time=time.strftime("%H:%M:%S"))
        self.ctx["inspection"] = result
        self.ctx["expected"] = expected_actions(result, mode=mode, shock=self.ctx["shock"])
        self.store["last_inspection"] = result
        if mode == "present" and result["status"] == "ok" and self.store["away_since"]:
            # 자리 비움 동안의 건드림 기록은 복귀 후 첫 정상 검사에서 한 번만 보고한다
            self.store.data.update(away_since=None, returned_at=None)
            self.store.save()
        if self.notifier:
            self.notifier.state(result)
        return result

    # ---------------- 정책·조회 ----------------
    def set_move_permission(self, item, allowed, zones=None):
        if item not in ITEMS:
            return {"error": f"등록되지 않은 물품: {item}. 가능한 물품: {list(ITEMS)}"}
        if not isinstance(allowed, bool):
            return {"error": "allowed는 true 또는 false"}
        perms = dict(self.store["permissions"])
        if not allowed:
            perms.pop(item, None)
        else:
            if zones:
                bad = [z for z in zones if z not in ZONES]
                if bad:
                    return {"error": f"없는 구역: {bad}. 가능한 구역: {list(ZONES)}"}
                perms[item] = sorted(set(zones), key=ZONES.index)
            else:
                perms[item] = "any"
        self.store["permissions"] = perms
        return {"ok": True, "permissions": perms, "applies_from": "next_inspection"}

    def get_last_inspection(self):
        last = self.store["last_inspection"]
        return last if last else {"error": "아직 검사 기록이 없음"}

    # ---------------- 액션 (정책표로 검증) ----------------
    def _check(self, key, value, safe_values):
        if value in safe_values:  # 끄기·내리기는 언제나 안전
            return None
        exp = self.ctx["expected"]
        if exp is None:
            return "이번 요청에 유효한 검사 결과가 없음. inspect_desk를 먼저 호출"
        if self.ctx["inspection"]["status"] != "ok":
            return f"판정 보류 중({self.ctx['inspection']['hold_reason']})이라 동작하지 않음"
        if exp[key] != value:
            return f"검사 결과와 맞지 않음 (정책상 {key}={exp[key]})"
        return None

    def _actuate(self, kind, value):
        a = self.cfg.actuator
        r = self.uno.command(kind, value, timeout=a.ack_timeout_s, retries=a.retries)
        if not r["ok"]:
            r["error"] = "장치 무응답" if r["reply"] == "TIMEOUT" else f"장치 오류: {r['reply']}"
        return r

    def set_led(self, color):
        if color not in COLORS:
            return {"error": f"없는 색: {color}. 가능한 색: {list(COLORS)}"}
        why = self._check("led", color, ("off",))
        return {"error": why} if why else self._actuate("LED", color)

    def set_flag(self, up):
        if not isinstance(up, bool):
            return {"error": "up은 true 또는 false"}
        why = self._check("flag", up, (False,))
        if why:
            return {"error": why}
        a = self.cfg.actuator
        return self._actuate("SERVO", a.flag_up_deg if up else a.flag_down_deg)

    def send_alert(self, level, message):
        if level not in ("info", "warning"):
            return {"error": "level은 info 또는 warning"}
        if not isinstance(message, str) or not message.strip():
            return {"error": "message가 비어 있음"}
        why = self._check("alert", level, ())
        if why:
            return {"error": why}
        message = message.strip()[: self.cfg.agent.alert_max_chars]
        return self.notifier.alert(level, message) if self.notifier else {"error": "알림 장치 없음"}

    # ---------------- 정책 완료 시 종료 ----------------
    def policy_complete(self):
        """이번 요청의 검사 결과에 맞는 LED·깃발·알림을 모두 실행했으면 True.
        실물 시험에서 모델이 알림 뒤에 요청하지 않은 허용 설정·재검사를 이어 불러 단계 제한에 걸렸다
        (16:28, 4번째 send_alert 뒤 set_move_permission → inspect_desk). 이 시점에서 루프를 끝낸다."""
        insp, exp = self.ctx["inspection"], self.ctx["expected"]
        if not insp or insp.get("status") != "ok" or not exp or not self.ctx["calls"]:
            return False
        if self.ctx["calls"][-1]["name"] not in ("set_led", "set_flag", "send_alert"):
            return False
        return not self.missing_actions()

    def final_answer(self):
        """정책 완료로 끝낼 때의 답변 (학습 데이터의 최종 답변과 같은 문장 틀)."""
        from .report import describe_actions, describe_inspection
        ok = [c for c in self.ctx["calls"] if not c["blocked"]]
        last = lambda n, k: next((c["arguments"].get(k) for c in reversed(ok) if c["name"] == n), None)  # noqa: E731
        acts = describe_actions(led=last("set_led", "color"), flag=last("set_flag", "up"),
                                alert=last("send_alert", "level"))
        return " ".join(x for x in (describe_inspection(self.ctx["inspection"]), acts) if x)

    # ---------------- 요청 끝: 빠진 액션 확인 ----------------
    def missing_actions(self):
        """정책상 해야 했는데 LLM이 하지 않은 액션 (평가·로그용, 자동으로 대신 실행하지 않는다)."""
        exp = self.ctx["expected"]
        if not exp:
            return []
        ok_calls = [c for c in self.ctx["calls"] if not c["blocked"]]

        def did(name, key, value):
            return any(c["name"] == name and c["arguments"].get(key) == value for c in ok_calls)

        out = []
        if exp["led"] and not did("set_led", "color", exp["led"]):
            out.append(f"set_led({exp['led']})")
        if exp["flag"] is not None and not did("set_flag", "up", exp["flag"]):
            out.append(f"set_flag({exp['flag']})")
        if exp["alert"] and not did("send_alert", "level", exp["alert"]):
            out.append(f"send_alert({exp['alert']})")
        return out
