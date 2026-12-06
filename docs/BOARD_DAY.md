# 보드 사용 시간 체크리스트 (학교, 10:00–17:00)

보드가 있는 시간은 **보드가 꼭 필요한 일**만 한다. 코드 수정·데이터 작성·Colab 학습은 보드 없는 시간에 한다.
각 항목의 결과(출력·사진)는 `results/`와 워크북 형식으로 바로 남긴다.

## 1회차 — 장치별 구동 (게이트 1)

- [ ] `git clone` (또는 `git pull`), `pip install -r requirements-jetson.txt`
- [ ] Uno 스케치 컴파일·업로드: `arduino-cli compile --fqbn arduino:avr:uno arduino/desk_uno`
- [ ] 시리얼 수동 확인: `LED 1 yellow` → `ACK 1 LED yellow`, `SERVO 2 100`, `LIGHT`, 스위치 → `BTN PRESSED`
- [ ] Nano 33 BLE 업로드 (`IMU_REV` 확인), Jetson에서 BLE 연결과 패킷 수신율 확인
- [ ] 카메라 인식 (`v4l2-ctl --list-devices`), 책상 구도 고정·구역 테이프, 사진 저장
- [ ] `yolo predict model=yolo11n.pt source=0`으로 책·컵·병 검출 확인 → 검출이 약한 소품 교체
- [ ] 원본 LLM 서버 켜기: `./scripts/start_server.sh qwen3-0.6b`, 평가셋으로 **튜닝 전** 점수
      `python3 finetune/eval_desk.py --tag q06-base` (functiongemma, qwen3-1.7b도)

## 2회차 — 전체 루프 (게이트 2)

- [ ] 에이전트 실물 실행: `python3 -m desk_agent.agent --uno /dev/ttyACM0 --imu N33-DESK --model yolo11n.pt --no-mqtt`
- [ ] 시연 순서대로 1회 성공 (기준 저장 → 노랑 → 컵 허용 → 빨강)
- [ ] 초기 실험으로 설정값 결정, `desk_agent/config.py`에 반영하고 근거 기록:
      conf_threshold, frames/min_agree, boundary_margin, 조도 dark_on/off, IMU touch_on/off/shock
- [ ] 시험 장면 사진 수집 (보정용 / 최종 평가용 분리) → `data/calib`, `data/test` + labels.json
- [ ] mosquitto 인증 broker + 휴대폰 앱 구독 확인

## 3회차 이후 — 측정

- [ ] FT GGUF 배포 후 **튜닝 후** 점수, 시나리오 `python3 -m desk_agent.scenario --llm http://localhost:8080`
- [ ] TensorRT 엔진 3종 빌드·측정 (`scripts/yolo_bench.py`), `nvpmodel`·`jetson_clocks` 기록
- [ ] 융합 vs 카메라 단독 비교 (같은 장면 세트), 전체 루프 지연 (`scripts/log_summary.py`), tegrastats
- [ ] Wi-Fi 끄고 오프라인 시연 리허설, 백업 영상 촬영
