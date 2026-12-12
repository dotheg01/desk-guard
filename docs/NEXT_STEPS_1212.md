# desk-guard 이어서 할 일 (2026-12-12 14:53 기준)

> 다른 Claude 세션이나 팀원이 이어받을 때 이 파일과 `CLAUDE.md`를 같이 주면 된다.
> 명령은 모두 **Jetson 터미널**(PowerShell SSH 또는 VS Code 원격 터미널)에서 실행한다. 다른 곳이면 따로 적었다.

---

## 0. 지금 상태 요약

| 항목 | 상태 |
| --- | --- |
| Jetson 접속 | **아이폰 핫스팟 `LeeiPhone`** 에 연결됨 → `ssh hansungai@172.20.10.7` 또는 `ssh hansungai@hansungai-desktop.local` |
| 핫스팟 우선순위 | `LeeiPhone` 자동 연결 우선순위 20으로 설정 완료 (핫스팟만 켜 두면 Jetson이 먼저 붙음) |
| 예비 접속 | 핫스팟이 꺼지면 학교 와이파이 `hansung-GTC`로 돌아감 → 그때 주소는 `223.194.133.137`(12-12 기준, 바뀔 수 있음) |
| 노트북 | 노트북도 **같은 핫스팟**에 연결해야 Jetson에 들어갈 수 있다 |
| 아이폰 핫스팟 | **설정 → 개인용 핫스팟** 화면을 열어 둔 상태에서만 새 기기가 붙는다. "호환성 최대화" 켜기 |
| LLM | v3 확정 (`~/models/q06desk_v3.gguf`) |
| YOLO | **v2 확정** (`models/desk_yolo11n_v2.pt`, GitHub에 있음). Jetson용 FP16 엔진은 **아직 안 만듦** |
| RGB LED | 12-12 도착. 배선 후 `hw_check` 아직 안 함 |
| MQTT | broker는 설치돼 있음. **비밀번호를 새로 정해야 함**(예전 비밀번호 노출됨) |
| 저장소 | public (`github.com/dotheg01/desk-guard`). Jetson에서 인증 없이 `git pull` 가능 |

### 장치 정보
- Uno: 보통 `/dev/ttyACM0`, Nano 33 BLE: 보통 `/dev/ttyACM1` — **재부팅·재연결하면 바뀔 수 있으니 매번 `arduino-cli board list`로 확인**
- IMU(Nano BLE) 주소: `D6:C3:94:B0:3B:67`
- 카메라: `/dev/video0`
- 핀: RGB R=D3·G=D5·B=D11(각 330Ω), 공통=GND / 스위치 D6(10kΩ 풀업) / CdS A0(10kΩ 분배) / 서보 신호 D9

### ⚠ 전원 주의 (12-10에 두 번 재부팅됨)
- USB 장치(Uno·Nano·카메라)는 **하나씩 천천히** 꽂는다. 꽂다가 SSH가 끊기면 Jetson 재부팅이다 (`uptime`으로 확인).
- **서보 빨강 선(5V)은 테스트할 때만** 연결하거나, 외부 5V(보조배터리 등)로 옮기고 GND만 Uno와 묶는다.
- Jetson 전원은 정품 19V 배럴잭 어댑터 사용.

---

## 1. 최신 코드와 YOLO v2 엔진 (약 10분)

```bash
cd ~/desk-guard
git pull
ls -lh models/            # desk_yolo11n_v2.pt (5.3MB) 있어야 함

# v2 FP16 TensorRT 엔진 (약 7분)
python3 -c "from ultralytics import YOLO; YOLO('models/desk_yolo11n_v2.pt').export(format='engine', half=True, imgsz=640, device=0)"
mv models/desk_yolo11n_v2.engine models/desk_yolo11n_v2_fp16.engine
```

- `CUDA` 관련 오류가 나면 `LD_LIBRARY_PATH`가 cudss·cusparselt 폴더만 가리키는지 확인 (`echo $LD_LIBRARY_PATH`, `~/.bashrc`에 설정돼 있음).
- 엔진을 만드는 7분 동안 2번(RGB LED)을 하면 시간이 절약된다.

### 실물 화면에서 v1 vs v2 점수 확인 (1분)
물건(책·컵·병)을 놓고:
```bash
python3 scripts/conf_probe.py --models models/desk_yolo11n_v2_fp16.engine models/desk_yolo11n_fp16.engine
```
- 책·컵·병 **통과 비율 80% 이상**, person 오검출 **0%** 면 OK.
- 결과 파일 `results/conf_probe_<시각>.json`은 보고서 근거 → 나중에 커밋.

---

## 2. RGB LED 확인 (5분)

```bash
arduino-cli board list                                   # Uno 포트 확인
python3 scripts/hw_check.py uno --port /dev/ttyACM0      # 포트는 위에서 본 것으로
```
- 빨강·초록·파랑 등이 **이름대로** 켜지면 OK.
- **색이 반대로**(빨강 요청 → 나머지 색) 나오면 공통 애노드 제품 →
  1. 긴 다리(공통)를 GND → **5V**로 옮긴다
  2. `arduino/desk_uno/desk_uno.ino` 20번째 줄 `#define COMMON_ANODE 0` → `1`
  3. 다시 업로드:
     ```bash
     arduino-cli compile --fqbn arduino:avr:uno arduino/desk_uno && \
     arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:uno arduino/desk_uno
     ```
- 서보가 떨리면: 12-10에 "움직인 뒤 0.7초 후 신호 끊기"로 고쳐 GitHub에 올려 둠. `git pull` 후 위 명령으로 다시 업로드.
- 업로드할 때 SSH가 끊기면 서보 빨강 선을 빼고 다시 한다.

---

## 3. MQTT 휴대폰 알림 (15분)

### 3-1. 비밀번호 새로 정하기 (예전 것은 노출돼서 폐기)
```bash
sudo mosquitto_passwd /etc/mosquitto/passwd desk     # 새 비밀번호 두 번 입력 (화면에 안 보임)
sudo systemctl restart mosquitto
```
- 비밀번호는 **채팅·문서에 쓰지 않는다.**

### 3-2. 에이전트가 쓸 환경변수 (루프를 켜는 터미널마다)
```bash
export DESK_MQTT_USER=desk DESK_MQTT_PASS='새비밀번호'
```

### 3-3. 아이폰 앱
- 앱: **MQTTool** (App Store). 안드로이드면 MyMQTT.
- 아이폰이 핫스팟 자체이므로 같은 망 → Host: **`172.20.10.7`**, Port `1883`, Username `desk`, Password 새 비밀번호.
- 구독: `aiot-hs/team00/#` (팀 ID 바꿨으면 `echo $DESK_MQTT_TEAM`으로 확인)

### 3-4. 연결 시험
```bash
mosquitto_pub -h localhost -u desk -P "$DESK_MQTT_PASS" -t "aiot-hs/team00/desk/alert" -m '{"level":"info","message":"휴대폰 연결 시험"}'
```
- 휴대폰에 메시지가 뜨면 성공.
- `Connection refused`면 `sudo systemctl status mosquitto` 결과 확인.
- 휴대폰에서 broker에 못 붙으면 `/etc/mosquitto/conf.d/`에 `listener 1883 0.0.0.0` 설정이 있는지 확인.

---

## 4. 실물 루프 켜기

### 터미널 1: LLM 서버
```bash
cd ~/desk-guard
./scripts/start_server.sh ft-qwen3-0.6b q06desk_v3.gguf     # 파일 이름만 (앞에 ~/models/ 자동)
curl -s localhost:8080/health                               # 다른 터미널에서 {"status":"ok"} 확인
```

### 터미널 2: 에이전트 (MQTT 켠 상태)
```bash
cd ~/desk-guard
export DESK_MQTT_USER=desk DESK_MQTT_PASS='새비밀번호'
python3 -m desk_agent.agent --uno /dev/ttyACM0 --imu D6:C3:94:B0:3B:67 \
  --model models/desk_yolo11n_v2_fp16.engine --log results/run_1212.jsonl
```
- MQTT 없이 시험할 때만 `--no-mqtt` 추가.
- 명령 예: `지금 책상 기억해 줘` → `y` / `책상 확인해 줘` / `컵은 옮겨도 돼` / `q`(종료)

---

## 5. 미룬 확인 (15분) — 12-09부터 미뤄 둠

책·컵·병 배치 → `지금 책상 기억해 줘` → `y` 후:
1. **자리 비움 버튼** → "자리 비움 시작" 메시지가 **한 번만** 나오는지 (12-09에 두 번 나온 적 있음)
2. 스톱워치 시작과 동시에 **병을 집어 책상 밖으로** → 몇 초 안에 휴대폰 경고가 오는지, **걸린 시간 기록**
3. **복귀 버튼** → 빨강 LED + 깃발 올림, 답변에 흔들림 횟수
- 결과를 이 파일 아래 "기록" 칸이나 `docs/FUSION_EXPERIMENT.md`에 적는다.

---

## 6. 센서 융합 실험 (30~40분, B2 가점 근거)

자세한 절차와 결과표: **`docs/FUSION_EXPERIMENT.md`** (명령은 v2 엔진·ACM0로 갱신해 둠).

| 실험 | 조건 | 횟수 | 로그 |
| --- | --- | --- | --- |
| 1. 몰래 건드리고 제자리 | A(카메라만, `--imu` 없이) / B(카메라+진동) | 각 5회 | `--log results/fusion_A_exp1.jsonl`, `fusion_B_exp1.jsonl` |
| 2. 물건 집어 간 뒤 알림까지 시간 | A / B | 각 5회 | `fusion_A_exp2.jsonl`, `fusion_B_exp2.jsonl` |
| 3. 주변 진동에 잘못 반응하지 않는지 | B만 | 5분 | `fusion_B_exp3.jsonl` |

- 조건 A 실행: 4번 명령에서 `--imu D6:C3:94:B0:3B:67`만 뺀다.
- 실험이 끝날 때마다 `q`로 끄고 다음 로그 이름으로 다시 켠다.
- 결과표의 `【】`를 실제 숫자로 채운다 (수치는 실제 측정값만).

---

## 7. 시연 리허설·영상 녹화 (40분~1시간)

대본: **`docs/DEMO_SCRIPT.md`** (장면 0~9, 3~4분 목표. 명령은 v2 엔진·ACM0로 갱신해 둠)
- **6번 장면은 한 명 더 필요** (자리 비운 사이 물건 집어 가는 역).
- 카메라는 **두드리는 책상과 분리**해 고정 (흔들리면 '옮겨짐' 오판). 받침 자리 테이프 표시.
- 휴대폰 하나는 MQTTool 구독 화면을 띄워 책상 옆에 세운다.
- 먼저 리허설 1회를 통째로 화면 녹화해 **백업 영상**으로 둔다. 그다음 장면별로 찍는다.
- 녹화 후: `cp -r logs/requests.jsonl results/inspect results/demo_1212/` (영상 속 숫자의 근거)

### 시연 장소가 다를 때 (배경이 바뀌면 YOLO가 흔들릴 수 있음)
- **흰 배경판(폼보드·전지)** 을 들고 가서 물건을 그 위에 올린다 (v2 학습 배경과 같게).
- 도착하면 1분 점검: `python3 scripts/conf_probe.py --models models/desk_yolo11n_v2_fp16.engine yolo11n.pt`
  - v2가 80% 이상이면 그대로. 기본 yolo11n이 더 좋으면 `--model yolo11n.pt`로 시연.

---

## 8. 보드 사용 끝날 때 (꼭)

### 8-1. 결과 파일 모으기 (Jetson → 노트북 다운로드 폴더)
```bash
cd ~/desk-guard
mkdir -p ~/board_1212
cp -r results/run_1212.jsonl results/fusion_*.jsonl results/conf_probe_1212*.json \
      results/hw_check_1212* results/inspect logs/requests.jsonl ~/board_1212/ 2>/dev/null
cd ~ && zip -qr board_1212.zip board_1212 && mv board_1212.zip ~/desk-guard/
```
→ VS Code 탐색기에서 `desk-guard/board_1212.zip` **오른쪽 클릭 → Download** → `C:\Users\dothe\Downloads`

### 8-2. 커밋 규칙
- **dotheg01 계정**, 커밋 메시지 **한국어**, **Co-Authored-By 등 AI 표기 넣지 않음** (팀 결정)
- AI를 쓴 내용은 `docs/AI_USAGE.md`에 날짜·단계·검증 한 줄씩
- `CLAUDE.md` 5·6절(결과·다음 할 일)도 갱신
- Jetson 쪽 untracked 결과 파일 때문에 `git pull`이 막히면 `~/results_backup`으로 옮긴 뒤 pull

---

## 9. 보드 없이 할 일

1. **보고서** `【】` 채우기 (Claude Docs 보고서: https://claude.ai/artifact/DJv7nCxJEZ4iFJ3UPoiAg7)
   - E2 근거: LLM v1→v2→v3 (`results/results_jetson_*.json`), YOLO v1→v2 (`docs/YOLO_DATA.md`), TensorRT 최적화(CPU 366 → FP16 25.4 ms)
   - 한계: 배경 과적합 발견 → 두 배경 학습 → 배경판으로 시연 환경 통일
2. **발표자료** (`docs/PRESENTATION_PLAN.md`)
3. **강좌 매핑표** (E4) — 주차별 실습(Lab.1 배선, Lab.2 MQTT, TensorRT, 파인튜닝 등)과 프로젝트 기능 연결
4. **[세진]** v3가 v2에서 바꾼 점 기록 → 보고서 E2 v1→v2→v3 설명
5. 센서 융합 실험표·시연 영상 편집

---

## 문제가 생기면

| 증상 | 해결 |
| --- | --- |
| Jetson에 SSH가 안 됨 | 아이폰 핫스팟 화면 켜기 → 노트북도 핫스팟 연결 → `ssh hansungai@hansungai-desktop.local`. 안 되면 `2..14 \| % { $ip="172.20.10.$_"; $c=New-Object Net.Sockets.TcpClient; if ($c.ConnectAsync($ip,22).Wait(500)) { "$ip SSH 열림" }; $c.Close() }` (PowerShell) |
| VS Code 터미널이 빈 화면 + 노란 `Pty 호스트` | 노란 표시 클릭 → Restart Pty Host. 안 되면 Jetson에서 `pkill -f vscode-server; rm -rf ~/.vscode-server` 후 재접속 |
| 기준 저장이 "검출이 불안정" | 책을 화면 가운데에 눕혀 두기. `conf_probe.py`로 점수 확인. 책 기준은 0.25로 이미 낮춰 둠 |
| "사람·손이 보여 기준을 저장하지 않음" | 화면 가장자리에 사람·팔이 없는지. v2 엔진을 쓰는지 확인 (v1은 흰 책상에서 사람 오검출) |
| IMU(BLE)를 못 찾음 | Nano USB 뺐다 꽂기. `bluetoothctl disconnect D6:C3:94:B0:3B:67` 후 다시 실행 |
| Uno 업로드 `not in sync` | 포트가 바뀐 것 → `arduino-cli board list`로 Uno 포트 확인 |
| 장치 꽂을 때 Jetson 꺼짐 | 전원 부족. 서보 빨강 선 빼기, 장치 하나씩, 정품 어댑터 |
| 서버 실행 시 "파일이 없습니다" | `start_server.sh`에는 **파일 이름만** (`q06desk_v3.gguf`) |

---

## 기록 (여기에 오늘 결과를 적어 두면 다음 세션이 이어받기 쉽다)

| 항목 | 결과 |
| --- | --- |
| v2 엔진 conf_probe (책·컵·병·사람 오검출) | 【】 |
| RGB LED hw_check | 【】 (공통 캐소드 / 애노드) |
| MQTT 휴대폰 수신 | 【】 |
| 자리 비움 메시지 1회 | 【】 |
| 병 집어 간 뒤 경고까지 시간 | 【】 초 |
| 복귀 시 빨강+깃발 | 【】 |
| 융합 실험 1~3 | `docs/FUSION_EXPERIMENT.md` 결과표 |
| 시연 영상 | 【】 |
