# AI 어시스턴트용 인수인계 (desk-guard)

이 파일은 팀원이 자기 Claude(또는 다른 AI)에게 이 프로젝트를 이어서 맡길 때 읽히는 문서다.
Claude Code로 이 저장소를 열면 자동으로 읽힌다. 채팅에서 쓸 때는 이 파일을 첨부하고
"desk-guard 프로젝트 이어서 하자"라고 말하면 된다. (저장소 접근이 없으면 필요한 파일을 같이 첨부한다)

## 1. 프로젝트 한 줄

지능형IoT통신시스템 2026 기말 프로젝트(2인 팀). Jetson Orin Nano에서 **파인튜닝한 소형 LLM 오케스트레이터**가
카메라(YOLO11n)·IMU(Nano 33 BLE)·조도·스위치 4종 센서의 인식 결과와 사용자 한국어 명령을 종합해,
책상 물품(책·컵·병)의 누락·이동·건드림을 RGB LED·서보 경고 깃발·MQTT 휴대폰 알림으로 알린다. 오프라인 동작.

채점 기준(안내문 2026-11-18): E1 시스템 구현 25 · E2 Fine-tuning 25 · E3 라이브 시연 10 · E4 강좌 활용 10 ·
E5 보고서(PDF) 10 · E6 GitHub·README 10 · E7 발표(7분)·질의응답(3분) 10, 가점 B1 AI 도구 +10(보고서·발표 양쪽) · B2 센서·액션 결합 +5.
감점: 기여도 누락·불일치 -10, 구매 내역 미기재 -5. 2인 팀은 기여도 균등 몫 50%.

## 2. 팀과 역할

| 담당 | 사람 | GitHub | 주 업무 |
| --- | --- | --- | --- |
| A · 하드웨어·비전 | 이승우 | dotheg01 (저장소 소유자) | 배선·스케치, 카메라·YOLO·TensorRT, 센서 융합 실험, MQTT |
| B · LLM·데이터 | (sews82) | sews82 | 생성기·Colab 파인튜닝·GGUF·모델 평가·루프 측정 |

자세한 체크리스트: `docs/ROLES.md`. 보드(Jetson)는 학교에서 10:00–17:00만 쓸 수 있다 → `docs/BOARD_DAY.md`.

## 3. 지켜야 할 규칙

- **커밋은 각자 자기 GitHub 계정으로.** 커밋 메시지는 한국어. AI 공동 작성자 표기(Co-Authored-By 등)는 넣지 않는다 (팀 결정).
  대신 AI를 쓴 내용은 `docs/AI_USAGE.md`에 날짜·단계·검증 내용을 한 줄씩 기록한다 (B1 가점 근거).
- **평가셋은 확정됐다 (2026-12-08, 124문항).** `finetune/eval/A.jsonl`(A 작성), `finetune/eval/B.jsonl`(B 작성).
  고치면 이미 측정한 점수와 비교가 깨지므로 수정하지 않는다. 새 문항이 꼭 필요하면 팀이 합의하고 새 파일로.
- **평가 문장을 학습 데이터에 넣지 않는다.** 생성기가 같은 문장을 자동으로 빼지만, 평가셋 문장을 보고
  비슷하게 베낀 템플릿을 생성기에 넣는 것도 하지 않는다 (일반적인 말투 패턴만 추가).
- **도구 스키마(`desk_agent/tools.py`)를 바꾸면 학습을 다시 해야 한다.** 학습·실행·평가가 모두 이 파일을 import한다.
- 수치는 실제 실행 결과만 기록한다. 측정 전 칸은 `【】`로 비워 둔다.
- 테스트: `python3 -m pytest -q` (보드 없이 30개 통과해야 함).

## 4. 구조 (핵심만)

```
desk_agent/   tools.py(도구 7개·시스템 프롬프트) executor.py(Guardrails) judge.py(판정·융합·정책표)
              agent.py(이벤트 큐 메인) llm.py(llama-server 호출) mock_llm.py(규칙 기반 기준선) scenario.py
              devices/ uno.py imu_ble.py camera.py notifier.py (각각 Fake 버전 포함)
arduino/      desk_uno/(RGB·서보·조도·스위치) desk_imu_ble/(IMU Notify)  ← 2026-12-08 실물 업로드·동작 확인
finetune/     make_desk_data.py + phrases.py(학습 데이터 생성기 v2) eval/(평가셋) evalset.py eval_desk.py
              Finetune_Colab_desk.ipynb
results/      실행 결과 JSON (Colab 점수 등)
docs/         ROLES EVAL_GUIDE COLAB_RUN BOARD_DAY WIRING PRESENTATION_PLAN AI_USAGE
```

도구 7개: save_baseline, inspect_desk, set_move_permission(item, allowed, zones?), get_last_inspection,
set_led(color), set_flag(up), send_alert(level, message). LED·깃발·알림은 이번 요청의 검사 결과와
정책표(judge.expected_actions)가 맞을 때만 실행된다 (끄기·내리기는 항상 허용).

## 5. 지금까지 결과

| 항목 | 값 | 근거 |
| --- | --- | --- |
| 규칙 기반 기준선 (MockLLM) | 55.6% (69/124) | `python3 finetune/eval_desk.py --llm mock` |
| Qwen3 0.6B 튜닝 전 → 후 (Colab 첫 호출, 생성기 v1) | 45.2% → 82.3% (102/124) | `results/colab_qwen3-0.6b_v1_s0_n1500.json` |
| v1 학습 후 오답 22개 | wrong_tool 11 · wrong_args 5 · unwanted_call 5 · no_call 1 | 허용+재검사 순서, 지난 결과 조회 표현, 잡담·직접 조작에 호출, 물품 인자 |
| Jetson 실측 v1 (2026-12-08) | 첫 호출 82.3% (Colab과 동일) · 전체 대화 70.2% · 문항당 1.91s · 55.4 tok/s · 시나리오 7/7 | `results_jetson_v1.json`, `scenario_v1_jetson.json` (Jetson results/, 커밋 예정) |
| Jetson 모델 비교 (2026-12-09, 세진) 첫 호출 / 전체 대화 | FunctionGemma 원본 12.9/12.1 · Qwen3 0.6B 원본 58.9/27.4 · Qwen3 1.7B 원본 61.3/28.2 · **v1 82.3/70.2 · v2 89.5/84.7 · v3 87.1/85.5** (v3는 서버 500 오류 1문항 포함) | `results/results_jetson_{fg-base,q06-base,q17-base,v1,q06-v2,q06-v3}.json` |
| 기본 yolo11n 책상 시험셋 50장 | conf 0.40 재현율 책 17.8% · 컵 95.1% · 병 77.8% · 사람 18.8% | `results/yolo_eval_base_yolo11n.json` |
| YOLO 학습 (2026-12-09) 고정 카메라 시험셋 R@0.4 전 → 후 | 책 61.5→76.9 · 컵 90.0→96.7 · 병 81.8→100 · 사람 85.7→85.7 (test_old: 책 17.8→100) | `docs/YOLO_DATA.md`, `models/desk_yolo11n.pt` |
| Jetson YOLO 추론 (2026-12-10) CPU / GPU / TRT FP16 / TRT INT8 | 366.1 / 35.6 / **25.4** / 21.7 ms, 물품 mAP50 0.970 / 0.970 / 0.969 / 0.959, R@0.4 동일 이상 → 시연은 FP16 | `docs/YOLO_DATA.md`, `results/yolo_eval_1210_*.json` |
| YOLO v2 (2026-12-10, 흰 책상 추가) test_white R@0.4 v1 → v2 | 책 59.6→98.2 · 컵 97.4→100 · 병 94.1→85.3 · 사람 정밀도 48.6→93.0 (v1은 한 배경에 과적합) | `docs/YOLO_DATA.md`, `models/desk_yolo11n_v2.pt` |
| YOLO v2 Jetson (12-13) CPU / GPU / FP16 / INT8 | 363.3 / 35.6 / **25.1** / 22.7 ms, mAP50 0.956 / 0.956 / 0.956 / 0.958. 실물(흰 책상) 책 통과 v1 2.5% → v2 100% | `results/yolo_eval_1213_*.json`, `conf_probe_1212_151117.json` |
| 시연 실물 루프 (12-12, v3 + v2 FP16, 39요청) | 전체 중앙값 3.14 s / p95 6.12 s, 비전 0.43 s, LLM 1.62 s, Serial 62 ms, Guardrail 차단 3건 | `results/summary_demo_1212.txt`, `demo_1212.jsonl` |
| 메모리·전력 (12-13 tegrastats) | RAM 3.1 GB(대기) → 최대 4.0 GB / 7.4 GB, VDD_IN 평균 5.2 W · 최대 15.9 W, GR3D 최대 99% | `results/tegrastats_*_1213.txt` |
| 시나리오 자동 검증 (12-13) | mock 7/7 · LLM v3 7/7, 인터넷 차단 상태 동작 확인 | `results/scenario_*_1213.json`, `offline_1213.jsonl` |

### 2026-12-08 보드 1회차에서 확인한 것
- 하드웨어 전부 동작: Uno(LED·서보·스위치·CdS, 포트 ACM1), Nano 33 BLE(IMU_REV 2 = BMI270, 16 Hz·손실 0), 카메라, MQTT(인증 broker, state·alert 수신).
- 조도: 실내 400~800, 가리면 84 → 기준 250/320 유지.
- 실물 루프 성공(LLM→도구→ACK), Guardrail 차단·HITL 확인 동작. 약점은 인식: 기본 YOLO가 위에서 본 책·종이컵·투명병을 불안정하게 잡음 (카메라도 손으로 들고 찍음).
- 고친 것: Uno READY 콜백 경합, BLE 재연결(GAP 이름·남은 연결), 충격 이벤트 쿨다운 5초·2초 대기, 카메라 옛 프레임 버리기, 답변 반복 정리, 정책 액션 완료 시 루프 종료.
- Jetson torch는 PyPI 일반판(CPU, 약 360ms/장). jetson-ai-lab 판은 libcudss 없음 → (12-10 해결: cudss<1 설치, 도커 없이 GPU·TensorRT 동작)
- YOLO 데이터 263장(손으로 든 카메라, 종이컵·투명병·흰 책) 자동 라벨 완료 → `docs/YOLO_DATA.md`. zip은 이승우 PC.

### 2026-12-09 보드 2회차에서 확인한 것
- 고정 카메라(책상 앞 낮은 위치, 옆에서 비스듬히) + 시연 물건(회색 하드커버 책·알루미늄 보틀·종이컵) 확정, 사진 205장 추가 → YOLO 학습.
- 실물 루프(v3 + desk_yolo11n) 28건, 요청당 중앙값 4.08s, 도구 호출 54번 중 6번 차단 (`results/requests_1209_board2.jsonl`).
  누락·복구·허용 이동·허용 물건 누락·어두움 보류·렌즈 가림 보류·자리 비움 충격·복귀 모두 의도대로.
- 기준값 확정: 진동 건드림 0.015 g · 해제 0.006 g · 큰 충격 0.025 g(물건 집기도 즉시 검사) (`results/imu_calib_1209_*.json`),
  조도 어두움 500 / 밝음 580 (손으로 가림 350~500).
- 고친 것: y/n에 'ㅛ' 허용, 검사 화면 시각별 보관, 렌즈 가림 → 손 보류, IMU 스케치 피크 유지, 자리 비움 저장 실패 시 재촬영·답변 바로잡기.
- 주의: 카메라는 두드리는 책상과 분리해 고정 (흔들리면 '옮겨짐' 오판). 카메라 받침 자리를 테이프로 표시.

### 2026-12-12·13 보드 3·4회차
- RGB(공통 캐소드)·서보·BLE·MQTT 휴대폰 수신 확인. Uno는 ACM1, IMU는 `--imu N33-DESK`(BLE 주소가 바뀜). 서보 혼 방향 때문에 깃발 올림 10°·내림 100°로 보정.
- 시연 영상 촬영(12-12), 인터넷 차단 + tegrastats 증빙(12-13). 편집본: 시연 2분 11초·백업 1분 (팀원 PC).
- 센서 융합 정량 실험(docs/FUSION_EXPERIMENT.md)은 시간 부족으로 하지 않음 → 시연 로그의 자리 비움 충격 사례로 B2 설명.
- 관찰된 LLM 오답: "LED 꺼 줘" 2회 거절(호출 없음), "모든 이동 허용 안 할게"에 컵만 해제하고 잘못 답함 → 보고서 한계.

## 6. 다음 할 일

1. 최종 보고서(PDF)·발표자료(7분) 완성. 기여도 %·구매 내역·제출일·영상 링크는 팀이 채움.
   보드 작업은 끝. 시연 당일: `git pull` → v2 FP16 엔진 → `--uno /dev/ttyACM1 --imu N33-DESK` (포트는 board list로 확인).
2. [보드 없이] 시연 대본·촬영 순서표, 센서 융합 실험표, 보고서 `【】` 채우기, 발표자료, 강좌 매핑표.
3. [B] v3가 v2에서 바꾼 점 기록 → 보고서 E2 v1→v2→v3 설명.
4. ~~YOLO GPU·TensorRT 최적화 전후 비교~~ 완료 (12-10, `docs/YOLO_DATA.md`). 실물 루프는 `--model models/desk_yolo11n_fp16.engine`.

## 7. 열린 사항

- 저장소는 2026-12-10 13:46에 다시 **public**으로 전환했다 (Jetson 인증 문제). 제출 때 public 유지 또는 교수 초대.
- 16주차 시연 날짜 미정. 스케치·BLE·MQTT는 실물 확인 완료, YOLO는 우리 데이터로 재학습 필요.
- 시드는 원래 "학번 끝 4자리" 안내였지만 v1은 0으로 돌렸다. 비교를 위해 v2도 0을 쓴다.
