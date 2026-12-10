"""시스템 전체 설정값.

초기 실험에서 정할 값(신뢰도 기준, 프레임 수, 구역 경계 유예 폭, 조도·IMU 기준)은
모두 여기 모아 두고, 실험으로 바꾼 값과 근거를 보고서에 기록한다.
"""
import os
from dataclasses import dataclass, field

ITEMS = ("book", "cup", "bottle")          # 감시하는 물품 (YOLO COCO 클래스 이름)
ZONES = ("left", "center", "right")        # 책상 구역 (카메라 화면 가로 3등분)
ITEM_KO = {"book": "책", "cup": "컵", "bottle": "병"}
ZONE_KO = {"left": "왼쪽", "center": "가운데", "right": "오른쪽"}
COLORS = ("green", "red", "blue", "yellow", "off")


@dataclass
class VisionConfig:
    conf_threshold: float = 0.40     # 이보다 낮은 검출은 버린다
    class_conf: dict = field(default_factory=lambda: {"book": 0.25})  # 물품별 기준 (책은 점수가 0.4 근처에서 흔들려 낮춤, 12-10)
    frames: int = 5                  # 한 번 검사할 때 찍는 프레임 수 (N)
    min_agree: int = 4               # N 중 이만큼 일치해야 위치·누락을 확정 (k)
    zone_bounds: tuple = (1 / 3, 2 / 3)  # 구역 경계 (화면 가로 비율)
    boundary_margin: float = 0.03    # 경계 ±이 범위의 중심점은 구역 미확정
    person_label: str = "person"     # 손·몸이 보이면 판정 보류
    recheck_rounds: int = 1          # IMU 근거 없이 변화가 보이면 다시 찍는 횟수

    def threshold(self, label):
        return self.class_conf.get(label, self.conf_threshold)


@dataclass
class LightConfig:
    ema_alpha: float = 0.3           # Lab.1 Part D의 EMA 계수
    # 12-08 측정 3회 (results/hw_check_1208_{135230,140535,153156}.json): 실내 780~810,
    #   손으로 가림 350~500 (꽉 덮으면 84). 손으로 가리는 시연이 되도록 500/580으로 올렸다.
    #   시연 장소 조명이 600 아래면 다시 잴 것 (scripts/hw_check.py light).
    dark_on: int = 500               # EMA가 이보다 낮아지면 '어두움' (판정 보류)
    dark_off: int = 580              # EMA가 이보다 높아지면 '밝음' (히스테리시스)
    samples: int = 8                 # 검사 한 번에 읽는 조도 샘플 수


@dataclass
class ImuConfig:
    # 2026-12-09 측정 (scripts/imu_calibrate.py, 피크 유지 스케치, results/imu_calib_1209_142149.json)
    #   가만히 ≤0.004 · 옆에서 걷기 ≤0.010 · 물건 집기/톡톡 ≤0.030 · 손바닥으로 세게 치기 0.068~0.113 g
    touch_on_g: float = 0.015        # |a| 편차가 이보다 크면 '건드림' 시작 (주변 진동 최대 0.010의 1.5배)
    touch_off_g: float = 0.006       # 이보다 작아지면 '건드림' 끝 (히스테리시스, 정지 잡음 0.004 위)
    shock_g: float = 0.025           # 이보다 크면 '큰 충격' → 자리 비움 중 즉시 검사.
    #   처음엔 0.05(톡톡 위)로 잡았으나, 물건을 집어 갈 때(최대 0.030)도 바로 검사·경고하도록 0.025로 낮췄다 (12-09 실물 시험).
    #   연속 두드림은 shock_cooldown_s로 묶인다.
    shock_cooldown_s: float = 5.0    # 큰 충격 이벤트는 이 간격 안에 한 번만 (연속 두드림에 검사가 줄줄이 쌓이지 않게)
    shock_settle_s: float = 2.0      # 충격 직후엔 카메라도 흔들려 '검출 불안정'이 나오므로 잠깐 기다렸다 검사
    min_gap_s: float = 1.0           # 이벤트 사이 최소 간격 (같은 흔들림 중복 방지)
    stale_s: float = 3.0             # 마지막 패킷이 이보다 오래되면 IMU 사용 불가


@dataclass
class ActuatorConfig:
    flag_up_deg: int = 100           # 경고 깃발을 올린 각도 (LLM은 각도를 정하지 않는다)
    flag_down_deg: int = 10
    ack_timeout_s: float = 1.0
    retries: int = 1


@dataclass
class AgentConfig:
    llm_url: str = "http://localhost:8080"
    max_steps: int = 6               # 한 요청에서 LLM 호출 최대 횟수 (13주차 MAX_STEPS)
    max_tokens: int = 256
    alert_max_chars: int = 80
    state_path: str = "state/desk_state.json"
    log_path: str = "logs/requests.jsonl"


@dataclass
class MqttConfig:
    host: str = "localhost"
    port: int = 1883
    # 비밀번호는 저장소에 넣지 않고 환경변수로 준다: export DESK_MQTT_USER=desk DESK_MQTT_PASS=...
    team_id: str = field(default_factory=lambda: os.environ.get("DESK_MQTT_TEAM", "team00"))
    username: str = field(default_factory=lambda: os.environ.get("DESK_MQTT_USER", ""))
    password: str = field(default_factory=lambda: os.environ.get("DESK_MQTT_PASS", ""))

    def topic(self, name):
        return f"aiot-hs/{self.team_id}/{name}"


@dataclass
class Config:
    vision: VisionConfig = field(default_factory=VisionConfig)
    light: LightConfig = field(default_factory=LightConfig)
    imu: ImuConfig = field(default_factory=ImuConfig)
    actuator: ActuatorConfig = field(default_factory=ActuatorConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    mqtt: MqttConfig = field(default_factory=MqttConfig)
