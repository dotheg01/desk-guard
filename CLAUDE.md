# AI 어시스턴트용 인수인계 (desk-guard)

이 파일은 팀원이 자기 Claude(또는 다른 AI)에게 이 프로젝트를 이어서 맡길 때 읽히는 문서다.
Claude Code로 이 저장소를 열면 자동으로 읽힌다. 채팅에서 쓸 때는 이 파일을 첨부하고
"desk-guard 프로젝트 이어서 하자"라고 말하면 된다. (저장소 접근이 없으면 필요한 파일을 같이 첨부한다)

## 1. 프로젝트 한 줄

지능형IoT통신시스템 2026 기말 프로젝트(2인 팀). Jetson Orin Nano에서 **파인튜닝한 소형 LLM 오케스트레이터**가
카메라(YOLO11n)·IMU(Nano 33 BLE)·조도·스위치 4종 센서의 인식 결과와 사용자 한국어 명령을 종합해,
책상 물품(책·컵·병)의 누락·이동·건드림을 RGB LED·서보 경고 깃발·MQTT 휴대폰 알림으로 알린다. 오프라인 동작.

채점 기준(안내문): E1 시스템 완성도 25 · E2 파인튜닝·전문가 모델 성능 입증 25 · E3 시연 15 · E4 강좌 매핑 10 ·
E5 발표 10 · E6 보고서·코드 15, 가점 B1 AI 활용 기록 +5 · B2 센서 융합·복수 액션 +5. 2인 팀은 기여도 균등 몫 50%.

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
- 테스트: `python3 -m pytest -q` (보드 없이 28개 통과해야 함).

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

### 2026-12-08 보드 1회차에서 확인한 것
- 하드웨어 전부 동작: Uno(LED·서보·스위치·CdS, 포트 ACM1), Nano 33 BLE(IMU_REV 2 = BMI270, 16 Hz·손실 0), 카메라, MQTT(인증 broker, state·alert 수신).
- 조도: 실내 400~800, 가리면 84 → 기준 250/320 유지.
- 실물 루프 성공(LLM→도구→ACK), Guardrail 차단·HITL 확인 동작. 약점은 인식: 기본 YOLO가 위에서 본 책·종이컵·투명병을 불안정하게 잡음 (카메라도 손으로 들고 찍음).
- 고친 것: Uno READY 콜백 경합, BLE 재연결(GAP 이름·남은 연결), 충격 이벤트 쿨다운 5초·2초 대기, 카메라 옛 프레임 버리기, 답변 반복 정리, 정책 액션 완료 시 루프 종료.
- Jetson torch는 PyPI 일반판(CPU, 약 360ms/장). jetson-ai-lab 판은 libcudss 없음 → GPU/TensorRT는 나중에 도커로.
- YOLO 데이터 263장(손으로 든 카메라, 종이컵·투명병·흰 책) 자동 라벨 완료 → `docs/YOLO_DATA.md`. zip은 이승우 PC.

## 6. 다음 할 일

1. **[A, 보드] 카메라 고정·시연 물건 확정**(머그컵·색 있는 병·그림 많은 책 후보를 미리보기 점수로 비교) → 고정 구도로 150장 추가 수집
   → 라벨 → `finetune/YOLO_Finetune_Colab.ipynb` 학습 → `finetune/yolo_eval.py`로 전후 비교.
2. **[A·B, 보드] 실물 루프 재시험**: 시연 모델(v3 추천, 검사·이벤트 범주가 가장 높음) + 고정 카메라 + (학습한) YOLO.
   요청 로그(`logs/requests.jsonl`)를 `results/`로 옮겨 커밋. MQTT 휴대폰 구독까지 확인.
3. [B] v3가 v2에서 바꾼 점(데이터 개수·생성기 변경)을 `docs/COLAB_RUN.md`나 커밋 메시지에 기록 → 보고서 E2 v1→v2→v3 설명.
4. 센서 융합 실험(카메라만 vs 카메라+IMU), 전체 루프 지연, (선택) YOLO TensorRT 도커.
5. 보고서 초안(Claude Docs, 이승우 계정)의 `【】` 채우기, 발표자료(`docs/PRESENTATION_PLAN.md`).

## 7. 열린 사항

- 저장소는 Colab 학습 때문에 **임시 public**이다. LLM 학습은 끝났고, YOLO Colab 노트북도 저장소를 clone하므로 YOLO 학습 후 이승우가 private으로 되돌린다.
- 16주차 시연 날짜 미정. 스케치·BLE·MQTT는 실물 확인 완료, YOLO는 우리 데이터로 재학습 필요.
- 시드는 원래 "학번 끝 4자리" 안내였지만 v1은 0으로 돌렸다. 비교를 위해 v2도 0을 쓴다.
