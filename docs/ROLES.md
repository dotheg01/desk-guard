# 역할 분담 — 내 책상 건드리지 마! (2인 팀)

크게 **A = 장치 쪽(하드웨어·비전)**, **B = 모델 쪽(LLM·데이터)** 으로 나누고, 문서와 시연은 함께 한다.
누가 어느 쪽을 맡을지 정하면 아래 이름 칸을 채운다.

| 담당 | 이름 | GitHub |
| --- | --- | --- |
| A · 하드웨어·비전 | | |
| B · LLM·데이터 | | |

## A · 하드웨어·비전

보드 시간(학교 10:00–17:00)에 하는 일이 많다. 학교에 자주 갈 수 있는 사람이 맡는다.

- [ ] Arduino Uno 배선과 스케치 업로드: RGB LED, 서보 경고 깃발, 조도센서, 스위치 (`arduino/desk_uno/`, `docs/WIRING.md`)
- [ ] Nano 33 BLE를 책상 밑에 붙이고 IMU 수신 확인 (`arduino/desk_imu_ble/`)
- [ ] 장치 점검 스크립트 실행: `python3 scripts/hw_check.py all` → 결과 `results/`에 저장
- [ ] 카메라 구도 잡기, 책상 구역(왼쪽·가운데·오른쪽) 테이프 표시, YOLO 검출 확인
- [ ] 판정 설정값 정하기 (신뢰도 기준, 조도 기준, IMU 흔들림 기준) → `desk_agent/config.py`에 반영하고 근거 기록
- [ ] YOLO를 TensorRT FP32·FP16·INT8로 변환해 속도·정확도 측정 (`scripts/yolo_bench.py`)
- [ ] 센서 융합 실험: 카메라 단독 vs 카메라+IMU+조도 오경보 비교
- [ ] MQTT broker(mosquitto) 설치·비밀번호 인증, 휴대폰 알림 확인
- [ ] 결선도 사진 → `docs/img/`

## B · LLM·데이터

Colab·PC로 집에서 할 수 있는 일이 많고, Jetson은 측정할 때 필요하다.

- [ ] 학습 데이터 생성기에 우리 말투·동의어 추가 (`finetune/phrases.py`)
- [ ] (평가셋 확정 후) Colab에서 Qwen3 0.6B, FunctionGemma 파인튜닝 → GGUF 변환 (`finetune/Finetune_Colab_desk.ipynb`)
- [ ] Jetson에 GGUF 올리고 서버 실행 (`scripts/start_server.sh`)
- [ ] 모델 5종 정확도·속도 비교: 원본 3종 + 튜닝 2종 (`finetune/eval_desk.py`)
- [ ] 전체 루프 응답 시간, 메모리·전력(tegrastats), Guardrail 차단 건수 정리 (`scripts/log_summary.py`)
- [ ] 시연 시나리오를 실제 LLM으로 리허설 (`python3 -m desk_agent.scenario --llm http://localhost:8080`)

## 함께

- [ ] **평가셋 검수·작성** — A는 `finetune/eval/A.jsonl`, B는 `finetune/eval/B.jsonl`만 고친다. 방법: `docs/EVAL_GUIDE.md`
  - A: 초안 검수 24개 (C01–C14, V01–V05, S01–S05) + 새로 39개
  - B: 초안 검수 28개 (P01–P09, M01–M04, L01–L04, N01–N09, O01–O02) + 새로 35개
  - 평가셋을 **확정한 뒤에** 본 학습을 한다
- [ ] 보고서 (Claude Docs 초안의 【】 칸 채우기) — 각자 맡은 절을 표시
- [ ] 발표자료·시연 리허설·백업 영상 (`docs/PRESENTATION_PLAN.md`)
- [ ] AI 활용 기록: 쓸 때마다 `docs/AI_USAGE.md`에 한 줄씩
- [ ] README 측정 결과 표 채우기

## 규칙

- **기여도**: 2인 팀은 균등 몫이 50%다. 50%보다 낮으면 모자란 %p만큼 개인 점수에서 빠진다. 한쪽이 바빠지면 중간에 일을 옮긴다.
- **커밋은 각자 자기 GitHub 계정으로** 한다. 커밋 이력이 기여도 확인 자료로 쓰일 수 있다.
- 보드 시간에는 보드가 꼭 필요한 일만 한다 (`docs/BOARD_DAY.md` 체크리스트).
- 처음 받을 때: 초대 수락 → `git clone https://github.com/dotheg01/desk-guard.git` → `pip install -r requirements-dev.txt` → `python3 -m pytest -q`가 통과하는지 확인.
