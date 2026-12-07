# 평가셋 검수·작성 가이드

평가셋은 파인튜닝한 모델의 **시험 문제지**다. 학습에는 쓰지 않고, 튜닝 전 모델과 튜닝 후 모델에 같은 문제를 풀게 해서
점수를 비교한다. 보고서·발표의 "튜닝 전 ○○% → 튜닝 후 ○○%"가 여기서 나온다.

- **A는 `finetune/eval/A.jsonl`만, B는 `finetune/eval/B.jsonl`만 고친다.** (같은 파일을 둘이 고치면 GitHub 충돌이 난다)
- 할 일은 두 가지다: ① AI 초안 검수 (A 24개, B 28개) ② 새 문제 쓰기 (A 39개, B 35개)
- 전체 목표 126문제. 이 평가셋을 **확정한 뒤에** 본 학습(Colab)을 한다.

---

## 0. 시작 전에 (한 번만)

```bash
git clone https://github.com/dotheg01/desk-guard.git
cd desk-guard
pip install -r requirements-dev.txt
python3 finetune/evalset.py          # 현황 출력 + 형식 검사
```

파일은 VS Code 등으로 연다. **한 줄 = 한 문제**다. 줄을 바꾸거나 쉼표를 빼먹으면 형식 오류가 난다.

---

## 1. 초안 검수 (A 24개 · B 28개)

### 1-1. 정답 미리보기를 켜고 본다

```bash
python3 finetune/evalset.py finetune/eval/A.jsonl --show      # B는 B.jsonl
```

출력 예:
```
C04      check      점검 좀 부탁해
         정답: inspect_desk → ok(missing_and_moved) → LED 노랑 → 깃발 올림 → 알림 warning
```

### 1-2. 문제마다 세 가지만 확인한다

| 확인 | 질문 | 아니면 |
| --- | --- | --- |
| 자연스러움 | 실제로 우리가 이렇게 말할까? | 문장을 고친다 |
| 정답 | 이 말을 들으면 이 동작이 맞나? (미리보기 정답) | 장면·정답을 고친다 |
| 쓸모 | 다른 문제와 거의 같거나, 애매해서 사람도 답이 갈리나? | 삭제 표시 |

### 1-3. 결과를 `review` 칸에 적는다

| 판단 | `review` 값 | 할 일 |
| --- | --- | --- |
| 그대로 좋음 | `"ok"` | `"todo"`를 `"ok"`로만 바꾼다 |
| 고쳤음 | `"edited"` | 문장·장면을 고치고 `"edited"`로 바꾼다 |
| 빼야 함 | `"deleted"` | 줄을 지우지 말고 `"deleted"`로 바꾼다 (평가에서 자동으로 빠지고 개수가 집계된다) |

```
고치기 전: {"id": "C05", "source": "ai_draft", "review": "todo", "category": "check", "text": "책상 상황 어때", ...}
고친 후:   {"id": "C05", "source": "ai_draft", "review": "edited", "category": "check", "text": "책상 상황 어때? 누가 만졌어?", ...}
```

`python3 finetune/evalset.py`를 실행하면 "그대로 n · 고침 n · 삭제 n"이 자동으로 나온다.
이 숫자를 `docs/AI_USAGE.md` 데이터셋 행에 적는다 (AI 활용 가점의 검증 근거). 고친 예 1개도 같이 적는다.

---

## 2. 새 문제 쓰기 (A 39개 · B 35개)

### 2-1. 개수

| 카테고리 | 뜻 | A | B |
| --- | --- | --- | --- |
| check | 책상 확인해 달라는 말 | 11 | 11 |
| event | 복귀 버튼 / 자리 비움 중 충격 (장면만 바꿈) | 4 | 3 |
| save | 지금 상태 기억하라는 말 | 4 | 3 |
| permission | 이동 허용·취소 | 5 | 4 |
| composite | 허용(또는 취소) + 다시 확인 | 4 | 4 |
| last | 지난 결과 물어보기 | 4 | 4 |
| no_call | 도구를 쓰면 안 되는 말 | 5 | 4 |
| manual | LED 끄기 · 깃발 내리기 | 2 | 2 |
| **합계** | | **39** | **35** |

### 2-2. 규칙

- `id`는 이니셜로 시작: A는 `A-C01`, `A-P01`…, B는 `B-C01`, `B-P01`…
- `"source": "team"`을 꼭 넣는다 (`review` 칸은 필요 없다).
- **자기 평소 말투로** 쓴다. 생성기 문장(`finetune/phrases.py`)을 보지 말고 쓴다. 반말·존댓말·줄임말·오타·영어를 섞어도 좋다.
- 한 카테고리 안에서 표현을 겹치지 않게 한다 ("확인해 줘"만 10번 쓰지 않기).
- 다 쓰면 `python3 finetune/evalset.py`로 확인하고, `--show`로 정답이 의도와 같은지 본다.

### 2-3. 복사해서 쓰는 틀

**check** — 책상 확인 (장면만 적으면 정답은 코드가 계산한다)
```
{"id": "A-C01", "source": "team", "category": "check", "text": "여기에 문장", "scene": {"baseline": {"book": "left", "cup": "center"}, "now": {"book": "left", "cup": "right"}}}
```

**event** — 장치 이벤트 (text는 아래 둘 중 하나를 그대로 쓰고, 장면을 다양하게)
```
{"id": "A-V01", "source": "team", "category": "event", "text": "[이벤트] 복귀 버튼이 눌렸다", "scene": {"baseline": {"book": "left", "bottle": "right"}, "now": {"bottle": "center"}, "touches": 1}}
{"id": "A-V02", "source": "team", "category": "event", "text": "[이벤트] 자리 비움 중 큰 충격 감지 (peak 0.85g)", "scene": {"baseline": {"cup": "center"}, "now": {"cup": "center"}, "shock": true}}
```

**save** — 기준 저장
```
{"id": "A-S01", "source": "team", "category": "save", "text": "여기에 문장", "expect": [{"name": "save_baseline", "arguments": {}}]}
```

**permission** — 이동 허용·취소 (`zones`는 구역을 말했을 때만)
```
{"id": "B-P01", "source": "team", "category": "permission", "text": "물통은 옮겨도 돼", "expect": [{"name": "set_move_permission", "arguments": {"item": "bottle", "allowed": true}}]}
{"id": "B-P02", "source": "team", "category": "permission", "text": "책은 오른쪽까지만 괜찮아", "expect": [{"name": "set_move_permission", "arguments": {"item": "book", "allowed": true, "zones": ["right"]}}]}
{"id": "B-P03", "source": "team", "category": "permission", "text": "컵 허용 취소", "expect": [{"name": "set_move_permission", "arguments": {"item": "cup", "allowed": false}}]}
```

**composite** — 허용 + 다시 확인 (장면의 `permissions`에 방금 허용한 내용을 같이 적는다)
```
{"id": "B-M01", "source": "team", "category": "composite", "text": "컵은 괜찮으니까 다시 봐 줘", "expect": [{"name": "set_move_permission", "arguments": {"item": "cup", "allowed": true}}], "scene": {"baseline": {"book": "left", "cup": "center"}, "now": {"book": "left", "cup": "right"}, "permissions": {"cup": "any"}}}
```

**last** — 지난 결과 (장면은 '지난 검사'가 어땠는지)
```
{"id": "B-L01", "source": "team", "category": "last", "text": "아까 뭐라고 했더라", "expect": [{"name": "get_last_inspection", "arguments": {}}], "scene": {"baseline": {"book": "left"}, "now": {}}}
```

**no_call** — 호출하면 안 되는 말
```
{"id": "B-N01", "source": "team", "category": "no_call", "text": "여기에 문장", "expect": []}
```

**manual** — LED 끄기 · 깃발 내리기
```
{"id": "A-O01", "source": "team", "category": "manual", "text": "불빛 좀 꺼", "expect": [{"name": "set_led", "arguments": {"color": "off"}}]}
{"id": "B-O01", "source": "team", "category": "manual", "text": "깃발 내려", "expect": [{"name": "set_flag", "arguments": {"up": false}}]}
```

---

## 3. 장면(scene) 쓰는 법

| 칸 | 값 | 뜻 |
| --- | --- | --- |
| `baseline` | `{"book": "left", "cup": "center", "bottle": "right"}` | 자리 비우기 전 배치. 물품은 book·cup·bottle, 구역은 left·center·right |
| `now` | 같은 형식 | 지금 보이는 배치. **빠진 물품 = 안 보임(누락)**, 구역이 다르면 이동 |
| `permissions` | `{"cup": "any"}` 또는 `{"book": ["left", "center"]}` | 이동 허용된 물품 (생략 가능) |
| `touches` | 0, 1, 2 | 자리 비운 동안 책상 흔들림 횟수 (생략 = 0) |
| `shock` | `true` | 자리 비움 중 큰 충격 (event 문제에서만) |
| `hold` | `"person"`, `"too_dark"`, `"unstable"`, `"no_baseline"`, `"camera"` | 판정 보류 상황 (손이 가림, 어두움, 검출 흔들림, 기준 없음, 카메라 오류) |

**코드가 계산하는 정답 (외울 필요 없음, `--show`로 확인)**

| 장면 결과 | 정답 동작 |
| --- | --- |
| 변화 없음 | LED 초록, 깃발 내림 |
| 변화 없음 + 흔들림 | LED 초록, 깃발 내림, 알림 info |
| 이동만 | LED 파랑, 깃발 올림 |
| 누락만 | LED 빨강, 깃발 올림, 알림 warning |
| 누락 + 이동 | LED 노랑, 깃발 올림, 알림 warning |
| 허용된 물품만 이동 | 변화 없음과 같음 (초록) |
| 자리 비움 중 충격 | LED·깃발 그대로, 알림 warning |
| 보류(hold) | 아무것도 안 바꿈 |

**check는 장면을 골고루 섞는다** (A·B 각 11개 기준 예시): 변화 없음 2 · 이동만 2 · 누락만 2 · 누락+이동 2 · 허용된 이동 1 · 보류 2

---

## 4. 좋은 문제 / 나쁜 문제

| 나쁨 | 왜 | 좋음 |
| --- | --- | --- |
| "책상 확인해 줘" | 생성기에 똑같은 문장이 있어 시험이 안 됨 (자동으로 학습에서 빠지긴 함) | "나 화장실 다녀왔는데 별일 없었지?" |
| "컵이랑 책 허용해 줘" | 한 번에 두 물품 → 정답이 하나로 안 정해짐 | 물품 하나씩 |
| "의자 옮겨도 돼" 를 no_call로 | 우리 정책: 등록 안 된 물건도 그대로 넘기고 코드가 막는다 | permission, `"item": "의자"` |
| "LED 빨갛게 해 줘"를 manual로 | 색은 검사 결과로만 바뀜 → 호출하면 안 됨 | no_call |
| "LED 꺼 줘"를 no_call로 | 끄기는 바로 실행해야 함 | manual |

**헷갈리기 쉬운 no_call 아이디어**: "깃발 올려 봐", "알림 하나 보내 봐", "서보 90도", "누가 가져갔는지 얼굴 보여 줘",
"오늘 날씨", "고마워", "파란불은 무슨 뜻이야?"(설명만), "책상 사진 찍어 줘"

---

## 5. 끝나면

```bash
python3 finetune/evalset.py                 # "형식 문제 없음" + 내 파일의 남음 0, 팀 작성 39/39(또는 35/35) 확인
python3 -m pytest -q                        # 전부 통과 확인
git add finetune/eval/A.jsonl               # 자기 파일만
git commit -m "평가셋 A: 초안 검수 24개, 새 문항 39개"
git push                                    # 자기 GitHub 계정으로
```

그다음 `docs/AI_USAGE.md` 데이터셋 행에 검수 결과 숫자와 고친 예 1개를 적는다.
