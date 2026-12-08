# 내 책상 건드리지 마! (desk-guard)

Jetson Orin Nano에서 파인튜닝한 LLM 오케스트레이터가 카메라(YOLO11n)·IMU·조도·스위치 4종 센서의 인식 결과와
사용자 한국어 명령을 종합해, 책상 물품의 누락·이동·건드림을 RGB LED·서보 경고 깃발·MQTT 알림으로 알리는 지능형 IoT 에이전트.
지능형IoT통신시스템 2026 기말 프로젝트.

시연 영상: (촬영 후 링크)

## 1. 시스템 구성

| 항목 | 내용 |
| --- | --- |
| 보드 | Jetson Orin Nano Dev Kit Super, JetPack 6.2 (L4T R36.4.3), Ubuntu 22.04, Python 3.10 |
| LLM 오케스트레이터 | Qwen3 0.6B (LoRA) 또는 FunctionGemma 270M (전체 학습), Q8_0 GGUF, llama-server (docker) |
| 전문가 모델 | YOLO11n (COCO: book·cup·bottle·person), ONNX → TensorRT FP32/FP16/INT8 |
| 마이컴 | Arduino Uno R3 (USB Serial), Arduino Nano 33 BLE (BLE Notify) |

**LLM에 제공하는 도구 7개** (`desk_agent/tools.py`)

| 도구 | 하는 일 |
| --- | --- |
| `save_baseline()` | 현재 물품·구역을 기준으로 저장 |
| `inspect_desk()` | 촬영·YOLO·기준 비교·IMU/조도 융합 → 누락·이동·건드림·보류 사유 |
| `set_move_permission(item, allowed, zones?)` | 물품 이동 허용 정책 |
| `get_last_inspection()` | 마지막 검사 결과 조회 (촬영·동작 없음) |
| `set_led(color)` | RGB LED (green·red·blue·yellow·off) |
| `set_flag(up)` | 서보 경고 깃발 |
| `send_alert(level, message)` | MQTT 휴대폰 알림 |

모든 호출은 실행 전에 `desk_agent/executor.py`(Guardrails)가 인자·범위와 정책표를 검사한다.

**센서·액추에이터와 핀 연결**: [docs/WIRING.md](docs/WIRING.md)

## 2. 디렉터리 구조

```
desk_agent/          Jetson 실행 코드
  agent.py           이벤트 큐 + 에이전트 루프 (메인)
  tools.py           도구 스키마·시스템 프롬프트 (학습·실행·평가 공용)
  executor.py        도구 실행 + Guardrails
  judge.py           구역 배정·기준 비교·센서 융합·정책표 (순수 함수)
  sensors.py         조도 EMA·히스테리시스, IMU 건드림 감지
  llm.py             llama-server 호출, 에이전트 루프
  report.py          도구 결과 → 한국어 보고 문장
  mock_llm.py        규칙 기반 흉내 (보드 없는 시험, 비교 기준선)
  scenario.py        시연 시나리오 자동 검증
  devices/           uno.py · imu_ble.py · camera.py · notifier.py (각각 가짜 장치 포함)
arduino/
  desk_uno/          Uno: RGB LED, 서보, 조도, 스위치
  desk_imu_ble/      Nano 33 BLE: IMU Notify
finetune/
  make_desk_data.py  학습 데이터 생성기
  eval/A.jsonl, B.jsonl 평가셋 (팀원별 파일)
  evalset.py         평가셋 → 기대 호출 순서
  eval_desk.py       튜닝 전후·모델별 채점
  Finetune_Colab_desk.ipynb  Colab 학습·GGUF 변환
scripts/             start_server.sh · yolo_bench.py · log_summary.py
tests/               pytest (보드 없이 실행)
docs/                WIRING.md · AI_USAGE.md · BOARD_DAY.md
```

## 3. 전문가 모델 준비

```bash
pip install ultralytics                     # bgloh/ai_iot Camera 실습 문서대로
python3 scripts/yolo_bench.py build --calib data/calib.yaml   # yolo11n.pt → models/yolo11n_{fp32,fp16,int8}.engine
```

## 4. LLM Fine-tuning (Colab)

- 노트북: `finetune/Finetune_Colab_desk.ipynb` (T4 GPU)
- 데이터: `finetune/make_desk_data.py --n 1500 --seed <학번 끝4>` → `train.jsonl`
  (형식: `{"kind", "messages": [system, user, assistant(tool_calls), tool, ..., 정답 assistant]}`)
- 평가셋: `finetune/eval/*.jsonl` (팀원별 파일, 작성법 `docs/EVAL_GUIDE.md`) — 학습 데이터와 같은 문장은 생성기가 자동으로 뺀다
- 순서: ① 준비 → 모델 선택 → ② 데이터 → ③ 학습 전 채점 → ④ 학습 → ⑤ 학습 후 채점 → ⑥ GGUF(Q8_0) → ⑦ 다운로드
- Jetson 전송: `scp qwen3-0.6b-desk-Q8_0.gguf hansungai@<JETSON_IP>:~/models/q06desk_s끝4.gguf`

## 5. Jetson 환경 설치

```bash
git clone https://github.com/dotheg01/desk-guard.git && cd desk-guard
pip install -r requirements-jetson.txt
sudo apt install mosquitto mosquitto-clients
sudo mosquitto_passwd -c /etc/mosquitto/passwd desk   # 인증 계정 (config.MqttConfig에 입력)
arduino-cli compile --fqbn arduino:avr:uno arduino/desk_uno && arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:uno arduino/desk_uno
arduino-cli compile --fqbn arduino:mbed_nano:nano33ble arduino/desk_imu_ble   # 업로드는 Nano 포트로
```

llama-server: `./scripts/start_server.sh ft-qwen3-0.6b q06desk_s1234.gguf` (docker, 포트 8080, `--jinja -c 4096 -ngl 99 --reasoning-budget 0`)

## 6. 실행 방법

```bash
sudo systemctl start mosquitto                       # ① broker
./scripts/start_server.sh ft-qwen3-0.6b <파일>        # ② LLM 서버
python3 -m desk_agent.agent --uno /dev/ttyACM0 --imu N33-DESK --model models/yolo11n_fp16.engine   # ③ 에이전트
```

보드 없이: `python3 -m desk_agent.agent --fake --llm mock` (`:scene`, `:btn`, `:bump`, `:dark` 명령으로 장치 흉내)

## 7. 검증 방법

```bash
python3 -m pytest -q                                  # 로직·Guardrails·평가기 (보드 불필요)
python3 -m desk_agent.scenario --llm mock             # 시연 시나리오 7개 (가짜 장치)
python3 -m desk_agent.scenario --llm http://localhost:8080   # 같은 시나리오를 실제 LLM으로
python3 finetune/eval_desk.py --llm http://localhost:8080 --tag q06-base   # 튜닝 전
python3 finetune/eval_desk.py --llm http://localhost:8080 --tag q06-ft     # 튜닝 후 (서버 모델 바꾼 뒤)
python3 scripts/yolo_bench.py bench --images data/test --labels data/test/labels.json
python3 scripts/log_summary.py logs/requests.jsonl    # 전체 루프 구간별 지연·차단 통계
```

**테스트 시나리오** (입력 → 전문가 모델 결과 → 기대 호출 → 기대 동작)

| 입력 | 관측 | 기대 호출 | 기대 동작 |
| --- | --- | --- | --- |
| 자리 비움 버튼 | 책·컵·병 안정 검출 | save_baseline | 기준 저장 |
| 책 치움, 컵 이동, 책상 흔듦 → 복귀 버튼 | 책 누락, 컵 center→right, 건드림 1 | inspect → set_led(yellow), set_flag(true), send_alert(warning) | 노랑, 깃발, 알림 |
| "컵은 옮겨도 돼. 다시 확인해 줘" | 책 누락, 컵 이동 허용 | set_move_permission(cup) → inspect → red, flag, warning | 빨강 |
| "아까 결과 다시 말해 줘" | — | get_last_inspection | 동작 없음 |
| 손을 넣고 확인 | person 검출 | inspect | 보류, 동작 없음 |

**측정 결과** (측정 후 채움)

| 항목 | 값 | 조건 |
| --- | --- | --- |
| 규칙 기반(MockLLM) 평가셋 정확도 | 첫 호출 55.6% (69/124) | 확정 평가셋 124문항, 2026-12-08 |
| Qwen3 0.6B 튜닝 전 → 후 (첫 호출, Colab) | 45.2% (56/124) → **82.3% (102/124)** | LoRA, 학습 1,500개 seed 0, T4, 2026-12-08. 전체 대화 정확도는 Jetson에서 측정 예정 |
| YOLO FP32 / FP16 / INT8 지연 (p95) | | |
| 전체 루프 응답 시간 (중앙값 / p95) | | |
| 메모리·전력 (tegrastats) | | |

## 8. 팀원 및 역할

담당별 할 일: [docs/ROLES.md](docs/ROLES.md)

| 팀원 | 역할 (산출물) | 기여도 |
| --- | --- | --- |
| | | |

## 참고

- 강의 저장소 [bgloh/ai_iot](https://github.com/bgloh/ai_iot): Serial(Lab.1)·MQTT(Lab.2)·Function Calling·Fine-tuning·BLE(Lab.4) 실습 코드를 바탕으로 고쳐 쓴 파일은 각 파일 머리에 출처를 적었다.
- AI 도구 활용 내역: [docs/AI_USAGE.md](docs/AI_USAGE.md)
