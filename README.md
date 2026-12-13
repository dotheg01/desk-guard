# 내 책상 건드리지 마! (desk-guard)

Jetson Orin Nano에서 파인튜닝한 LLM 오케스트레이터(Qwen3 0.6B)가 카메라(YOLO11n)·IMU·조도·스위치 4종 센서의 인식 결과와
사용자 한국어 명령을 종합해, 책상 물품(책·컵·병)의 누락·이동·건드림을 RGB LED·서보 경고 깃발·MQTT 휴대폰 알림으로 알리는
지능형 IoT 에이전트. LLM과 전문가 모델의 추론은 모두 Jetson 안에서 한다 (인터넷을 끊은 상태에서도 동작).
지능형IoT통신시스템 2026 기말 프로젝트 (이승우 · 김세진).

시연 영상: [시연 2분 11초](https://youtu.be/kn9RcCah3Zw) · [백업 1분](https://youtu.be/Um-NLFKfYKc) · 최종 보고서: [docs/desk-guard_최종보고서.pdf](docs/desk-guard_최종보고서.pdf)

## 1. 시스템 구성

| 항목 | 내용 |
| --- | --- |
| 보드 | Jetson Orin Nano Dev Kit Super, JetPack 6.2 (L4T R36.4.3), Ubuntu 22.04, Python 3.10, 전력 모드 MAXN_SUPER |
| LLM 오케스트레이터 | Qwen3 0.6B + LoRA 파인튜닝(v3), Q8_0 GGUF 610 MB, llama-server (docker `ghcr.io/nvidia-ai-iot/llama_cpp:r36.4-tegra-aarch64-cu126-22.04`) |
| 전문가 모델 | YOLO11n을 우리 책상 사진으로 추가 학습한 `models/desk_yolo11n_v2.pt` → TensorRT FP16 엔진 (book·cup·bottle·person) |
| 센서 | 카메라 Logitech C270 (USB), Nano 33 BLE IMU (BMI270, BLE 16 Hz), 조도센서 CdS, 택트 스위치 |
| 액추에이터 | RGB LED, 서보 SG90 경고 깃발, MQTT 휴대폰 알림 (mosquitto 인증 broker) |
| 마이컴 | Arduino Uno R3 (USB Serial, `arduino/desk_uno`), Arduino Nano 33 BLE (BLE Notify, `arduino/desk_imu_ble`) |

**LLM에 제공하는 도구 7개** (`desk_agent/tools.py`)

| 도구 | 하는 일 |
| --- | --- |
| `save_baseline()` | 현재 물품·구역을 기준으로 저장 |
| `inspect_desk()` | 촬영 5프레임·YOLO·기준 비교·IMU/조도 융합 → 누락·이동·건드림·보류 사유·verdict |
| `set_move_permission(item, allowed, zones?)` | 물품 이동 허용 정책 |
| `get_last_inspection()` | 마지막 검사 결과 조회 (촬영·동작 없음) |
| `set_led(color)` | RGB LED (green·red·blue·yellow·off) |
| `set_flag(up)` | 서보 경고 깃발 (각도는 LLM이 정하지 않음) |
| `send_alert(level, message)` | MQTT 휴대폰 알림 |

모든 호출은 실행 전에 `desk_agent/executor.py`(Guardrails)가 인자 범위와 정책표(`judge.expected_actions`)를 검사한다.
LED·깃발·알림은 이번 요청의 검사 결과와 정책표가 맞을 때만 실행된다 (끄기·내리기는 항상 허용).

**센서·액추에이터 핀 연결**: [docs/WIRING.md](docs/WIRING.md) — RGB R/G/B = D3/D5/D11(각 330 Ω), 스위치 D6(10 kΩ 풀업),
CdS A0(10 kΩ 분압), 서보 신호 D9.

## 2. 디렉터리 구조

```
desk_agent/          Jetson 실행 코드
  agent.py           이벤트 큐(명령·버튼·IMU 충격) + 에이전트 루프 (메인)
  tools.py           도구 스키마·시스템 프롬프트 (학습·실행·평가 공용)
  executor.py        도구 실행 + Guardrails
  judge.py           구역 배정·다중 프레임 합의·기준 비교·센서 융합·정책표 (순수 함수)
  sensors.py         조도 EMA·히스테리시스, IMU 건드림 감지
  llm.py             llama-server 호출, 에이전트 루프
  config.py          기준값 (조도·IMU·YOLO·서보 각도·MQTT)
  mock_llm.py        규칙 기반 기준선 (보드 없는 시험)
  scenario.py        시연 시나리오 7개 자동 검증
  devices/           uno.py · imu_ble.py · camera.py · notifier.py (각각 가짜 장치 포함)
arduino/             desk_uno/ (RGB·서보·조도·스위치), desk_imu_ble/ (IMU Notify)
finetune/
  make_desk_data.py, phrases.py   LLM 학습 데이터 생성기 (1,500개, 시드 0)
  eval/A.jsonl, B.jsonl           평가셋 124문항 (팀원이 작성·검수, 학습에 사용 안 함)
  eval_desk.py, evalset.py        튜닝 전후·모델별 채점 (첫 호출 / 전체 대화)
  Finetune_Colab_desk.ipynb       LLM Colab 학습·GGUF 변환
  YOLO_Finetune_Colab.ipynb       YOLO Colab 학습 (v1·v2)
  yolo_autolabel*.py, yolo_export*.py, yolo_build3.py   YOLO 데이터 자동 라벨·분할
  yolo_eval.py                    YOLO 정확도·지연 측정
scripts/             start_server.sh · yolo_gpu_bench.sh · conf_probe.py · log_summary.py · hw_check.py · camera_preview.py · imu_calibrate.py
models/              desk_yolo11n.pt (v1), desk_yolo11n_v2.pt (v2, 시연용)
results/             측정 결과 원본 (JSON·로그·tegrastats)
tests/               pytest 30개 (보드 없이 실행)
docs/                WIRING · YOLO_DATA · AI_USAGE · DEMO_SCRIPT · BOARD_DAY 등
```

## 3. 전문가 모델 준비

모델 파일은 저장소의 `models/desk_yolo11n_v2.pt`(5.3 MB). TensorRT 엔진은 GPU 전용이라 Jetson에서 만든다.

```bash
# ONNX → TensorRT FP16 엔진 (약 7분) → models/desk_yolo11n_v2_fp16.engine
python3 -c "from ultralytics import YOLO; YOLO('models/desk_yolo11n_v2.pt').export(format='engine', half=True, imgsz=640, device=0)"
mv models/desk_yolo11n_v2.engine models/desk_yolo11n_v2_fp16.engine

# CPU·GPU(PyTorch FP32)·TensorRT FP16·INT8 비교 (INT8 보정·시험에 desk_yolo2/ 데이터 필요, 약 15분)
sed -i 's/desk_yolo11n/desk_yolo11n_v2/g' scripts/yolo_gpu_bench.sh && bash scripts/yolo_gpu_bench.sh; git checkout scripts/yolo_gpu_bench.sh
```

- 학습: `finetune/YOLO_Finetune_Colab.ipynb` (T4, yolo11n, epoch 80, 시드 0). 데이터 구성·결과: [docs/YOLO_DATA.md](docs/YOLO_DATA.md)
- 데이터 사진(`desk_yolo3.zip`, 사진 694장)은 사람이 찍혀 있어 저장소에 넣지 않았다. 필요하면 팀에 요청.

## 4. LLM Fine-tuning (Colab)

- 노트북: `finetune/Finetune_Colab_desk.ipynb` — [Open in Colab](https://colab.research.google.com/github/dotheg01/desk-guard/blob/main/finetune/Finetune_Colab_desk.ipynb) (T4 GPU)
- 데이터: `python3 finetune/make_desk_data.py --n 1500 --seed 0` → `train.jsonl`
  (형식: `{"kind", "messages": [system, user, assistant(tool_calls), tool, ..., 정답 assistant]}`, 평가셋과 같은 문장은 자동 제외)
- 평가셋: `finetune/eval/A.jsonl`, `B.jsonl` (124문항, 작성법 `docs/EVAL_GUIDE.md`)
- 순서: ① 준비 → ② 데이터 → ③ 학습 전 채점 → ④ LoRA 학습 (r 16, α 32, lr 2e-4, epoch 2) → ⑤ 학습 후 채점 → ⑥ GGUF(Q8_0) → ⑦ 다운로드
- Jetson 전송: `scp q06desk_v3.gguf hansungai@<JETSON_IP>:~/models/`

## 5. Jetson 환경 설치

```bash
git clone https://github.com/dotheg01/desk-guard.git && cd desk-guard
pip install -r requirements-jetson.txt
# GPU용 torch (PyPI 일반판은 CPU 전용) — jetson-ai-lab 인덱스
pip install --index-url https://pypi.jetson-ai-lab.io/jp6/cu126 torch==2.11.0   # torchvision이 없으면 같은 인덱스에서 설치
pip install "nvidia-cudss-cu12<1" nvidia-cusparselt-cu12 onnx onnxslim "matplotlib>=3.8"
# LD_LIBRARY_PATH에는 cudss·cusparselt 폴더만 추가한다 (다른 CUDA 13 라이브러리가 섞이면 cuDNN 초기화 실패)
echo "export LD_LIBRARY_PATH=$(python3 -c 'import nvidia.cudss as a,nvidia.cusparselt as b;print(list(a.__path__)[0]+"/lib:"+list(b.__path__)[0]+"/lib")'):\$LD_LIBRARY_PATH" >> ~/.bashrc
python3 -c "import torch; print(torch.cuda.is_available())"        # True

sudo apt install mosquitto mosquitto-clients
sudo mosquitto_passwd -c /etc/mosquitto/passwd desk                  # 인증 계정 (비밀번호는 저장소에 넣지 않음)
arduino-cli board list                                               # Uno·Nano 포트 확인 (재연결마다 바뀔 수 있음)
arduino-cli compile --fqbn arduino:avr:uno arduino/desk_uno && arduino-cli upload -p <Uno 포트> --fqbn arduino:avr:uno arduino/desk_uno
arduino-cli compile --fqbn arduino:mbed_nano:nano33ble arduino/desk_imu_ble && arduino-cli upload -p <Nano 포트> --fqbn arduino:mbed_nano:nano33ble arduino/desk_imu_ble
```

GGUF 파일은 `~/models/`에 둔다. llama-server 옵션: `--jinja -c 4096 -ngl 99 --port 8080 --reasoning-budget 0` (`scripts/start_server.sh`).

## 6. 실행 방법

```bash
sudo systemctl start mosquitto                                      # ① broker
./scripts/start_server.sh ft-qwen3-0.6b q06desk_v3.gguf             # ② LLM 서버 (파일 이름만)
read -s -p "MQTT 비밀번호: " DESK_MQTT_PASS; echo; export DESK_MQTT_USER=desk DESK_MQTT_PASS
python3 -m desk_agent.agent --uno /dev/ttyACM1 --imu N33-DESK \
  --model models/desk_yolo11n_v2_fp16.engine --log results/run.jsonl   # ③ 에이전트 (Uno 포트는 board list로 확인)
```

- 입력 예: `지금 책상 기억해 줘` → `y` / `책상 확인해 줘` / `컵은 옮겨도 돼` / 스위치 = 자리 비움·복귀 / `q` 종료
- 휴대폰: MQTT 앱(MQTTool·MyMQTT)으로 broker(Jetson IP:1883, 계정 desk)에 접속해 `aiot-hs/team00/#` 구독
- 카메라 구도 확인: `python3 scripts/camera_preview.py --web --model models/desk_yolo11n_v2_fp16.engine --port 8090`
- 보드 없이: `python3 -m desk_agent.agent --fake --llm mock` (`:scene`, `:btn`, `:bump`, `:dark` 명령으로 장치 흉내)
- 인터넷 없이 동작 확인: `sudo ip route del default` → `ping 8.8.8.8` 실패 확인 → 같은 명령으로 실행 (되돌리기: `sudo nmcli connection up <와이파이>`)

## 7. 검증 방법

```bash
python3 -m pytest -q                                          # 30개 통과 (로직·Guardrails·평가기, 보드 불필요)
python3 -m desk_agent.scenario --llm mock                     # 시연 시나리오 7개 (가짜 장치) → 7/7
python3 -m desk_agent.scenario --llm http://localhost:8080    # 같은 시나리오를 실제 LLM(v3)으로 → 7/7
python3 finetune/eval_desk.py --llm http://localhost:8080 --tag q06-v3      # 평가셋 124문항 채점
python3 finetune/yolo_eval.py --data desk_yolo2 --device 0 --models models/desk_yolo11n_v2_fp16.engine
python3 scripts/conf_probe.py --models models/desk_yolo11n_v2_fp16.engine   # 지금 카메라 화면에서 물품별 점수 안정성
python3 scripts/log_summary.py results/run.jsonl              # 전체 루프 구간별 지연·Guardrail 차단 통계
```

**테스트 시나리오** (입력 → 전문가 모델 결과 → 기대 호출 → 기대 동작)

| 입력 | 관측 | 기대 호출 | 기대 동작 |
| --- | --- | --- | --- |
| "지금 책상 기억해 줘" | 책·컵·병 안정 검출 | save_baseline | 기준 저장 |
| 병을 치우고 "책상 확인해 줘" | 병 누락 | inspect_desk → set_led(red), set_flag(up), send_alert(warning) | 빨강, 깃발, 알림 |
| "컵은 옮겨도 돼" → 컵 이동 → 확인 | 컵 이동(허용) | set_move_permission(cup) → inspect_desk → set_led(green) | 초록 |
| 자리 비움 버튼 → 물건 집어 감 | IMU 큰 충격, 책 누락 | inspect_desk → send_alert(warning) | 휴대폰 경고 (LED·깃발 유지) |
| 손을 넣거나 조도센서를 가리고 확인 | person 검출 / 어두움 | inspect_desk | 판정 보류, 동작 없음 |
| "LED 파랑으로 켜 줘" | — | (호출 없음 또는 차단) | 동작 없음 |

**측정 결과** (원본: `results/`)

| 항목 | 값 | 근거 |
| --- | --- | --- |
| LLM 전체 대화 정확도 (Jetson, 124문항) | Qwen3 0.6B 원본 27.4% → 튜닝 v3 **85.5%** (첫 호출 58.9% → 87.1%) | `results/results_jetson_q06-base.json`, `..._q06-v3.json` |
| LLM 생성 속도 | 58.5 tok/s (Q8_0, MAXN_SUPER) | 같은 파일 |
| YOLO v2 추론 (고정 카메라 시험셋 40장) | CPU 363.3 / GPU FP32 35.6 / **TRT FP16 25.1** / TRT INT8 22.7 ms, 물품 mAP50 0.956 / 0.956 / 0.956 / 0.958 | `results/yolo_eval_1213_211429.json`, `..._211440.json` |
| YOLO v1 → v2 (흰 책상 시험셋 60장 R@0.4) | 책 59.6 → **98.2%**, 사람 정밀도 48.6 → 93.0% | `results/yolo_eval_1210_v2_testwhite.json` |
| 전체 루프 (시연, YOLO FP16, 39요청) | 중앙값 **3.14 s** / p95 6.12 s (비전 0.43 s, LLM 1.62 s, Serial 62 ms) | `results/summary_demo_1212.txt` |
| 메모리·전력 (tegrastats) | RAM 3.1 GB(대기, LLM 서버) → 최대 4.0 GB / 7.6 GB (4,024 / 7,620 MB), VDD_IN 평균 5.2 W · 최대 15.9 W, GPU 최대 99% | `results/tegrastats_*_1213.txt` |
| 시연 시나리오 자동 검증 | mock 7/7, LLM v3 7/7 | `results/scenario_*_1213.json` |

## 8. 팀원 및 역할

| 팀원 | 역할 (산출물) | 기여도 |
| --- | --- | --- |
| 이승우 (dotheg01) | 에이전트 핵심 로직·도구·Guardrails, Arduino 스케치 2종, YOLO 데이터·학습(v1·v2)·TensorRT 최적화, 센서 기준값 측정, 평가셋 A, 생성기 v2, 보드 측정, 시연 영상 편집 | 50% |
| 김세진 (sews82) | 평가셋 B, 생성기 말투·동의어 추가와 누수 검사, Colab v2·v3 학습·GGUF, Jetson 모델 6종 평가, 12-12 보드 점검(서보·BLE·MQTT), 시연 촬영, 보고서 초안, 발표 | 50% |

담당별 할 일: [docs/ROLES.md](docs/ROLES.md)

## 참고

- 강의 저장소 [bgloh/ai_iot](https://github.com/bgloh/ai_iot): Serial(Lab.1)·MQTT(Lab.2)·Function Calling·Fine-tuning·BLE(Lab.4) 실습 코드를 바탕으로 고쳐 쓴 파일은 각 파일 머리에 출처를 적었다.
- AI 도구 활용 내역: [docs/AI_USAGE.md](docs/AI_USAGE.md)
