"""학습 데이터용 말투 조각과 조합 함수.

문장을 통째로 나열하는 대신 (앞말) + (대상) + (서술어·어미)를 조합해 표현 수를 늘린다
(14주차 make_train_data.py의 LED_WORDS × ON_VERBS 방식). 평가셋은 팀이 따로 쓰므로 여기 문장과 겹치지 않게
생성기가 걸러 낸다.
"""
import random

from desk_agent.report import josa

PREFIX = ["", "", "", "지금 ", "혹시 ", "잠깐 ", "얼른 ", "나 왔어, ", "저기 ", "음 ", "빨리 ", "한번 ", "야 ", "아 ", "있잖아 "]
DESK = ["책상", "내 책상", "자리", "책상 위", "내 자리", "내 물건들", "책상 위 물건", "물건들", "내 짐", "책상 주변", "내 책상 위", "제 책상", "제 자리"]
CHECK_VERB = ["확인해 줘", "확인해줘", "확인 좀", "확인 좀 해 줘", "검사해 줘", "검사해", "봐 줘", "좀 봐줘",
              "점검해 줘", "체크해 줘", "체크", "살펴봐 줘", "확인해 주세요", "확인 부탁해", "봐줄래?",
              "확인할 수 있어?", "검사 좀 해 줄래?", "확인 고고", "한번 훑어봐 줘", "상태 알려 줘", "확인 부탁드려요", "체크 좀 해줘", "살펴봐", "확인해 줄래?", "봐 주세요"]
CHECK_QUESTION = ["{d} 그대로야?", "{d} 괜찮아?", "누가 {d} 건드렸어?", "{d} 이상 없어?", "{d} 바뀐 거 있어?",
                  "뭐 없어진 거 있어?", "누가 손댄 거 같은데 봐 줘", "내 물건 다 있어?", "자리 비운 사이에 뭐 변했어?", "{d} 무사해?", "{d} 아무도 안 건드렸지?", "{d} 멀쩡해?", "자리 비운 동안 무슨 일 있었어?"]
CHECK_EN = ["check my desk", "inspect the desk", "is my desk ok?", "anything missing?", "check desk please", "is everything still there?", "did anyone touch my stuff?", "scan the desk", "how's my desk?"]

SAVE_OBJ = ["지금 상태", "지금 책상", "이 배치", "현재 상태", "지금 모습", "이 상태", "책상 상태", "지금 배치", "지금 놓인 그대로", "현재 배치", "지금 이대로"]
SAVE_VERB = ["기억해 줘", "기억해", "저장해 줘", "저장", "기준으로 해 줘", "기준으로 저장해", "외워 둬", "기억해둬",
             "기록해 줘", "등록해 줘", "새 기준으로 해", "기억해 주세요", "저장해 둬", "외워 놔", "저장 부탁해"]
SAVE_EN = ["remember the desk now", "save this layout", "set this as baseline", "remember this setup", "keep this as the reference"]

ALLOW_VERB = ["옮겨도 돼", "옮겨도 괜찮아", "움직여도 돼", "움직여도 상관없어", "건드려도 돼", "위치 바뀌어도 괜찮아",
              "옮겨져도 알리지 마", "신경 쓰지 마", "상관없어", "이동 허용해 줘", "자리 바뀌어도 돼", "치워져도 괜찮아",
              "옮겨도 됩니다", "이동해도 봐줄게", "치워도 돼", "움직여도 괜찮아요", "건드려도 괜찮아", "옮겨져도 알림 안 줘도 돼", "자리 바꿔도 괜찮아"]
ALLOW_ZONE_FORM = ["{z}까지는 옮겨도 돼", "{z}{ro}만 옮겨도 괜찮아", "{z} 쪽으로는 움직여도 돼", "{z} 이동만 허용해 줘",
                   "{z}에 있어도 괜찮아", "{z}{ro} 가는 건 괜찮아", "{z} 안에서는 움직여도 돼"]
DENY_FORM = ["이제 {i}도 옮기면 알려 줘", "{i} 이동 허용 취소해 줘", "{i}{eun} 다시 옮기면 안 돼", "{i}도 감시해 줘",
             "{i} 허용 해제", "{i} 다시 지켜봐 줘", "{i}{eun} 이제 건드리면 알려줘", "{i} 허용 끝", "{i}도 다시 체크해",
             "{i} 위치 바뀌면 알려 줘", "{i} 다시 감시 대상으로 해 줘", "{i}{eun} 옮기면 바로 알려 줘"]
THEN = [". ", " 그리고 ", "하고 ", ", ", " 그다음 "]
THEN_CHECK = ["다시 확인해 줘", "다시 봐 줘", "다시 검사해 줘", "확인도 해 줘", "책상 확인", "바로 검사해",
              "한 번 더 봐 줘", "재검사해 줘", "다시 체크", "한 번 더 확인해 줘", "다시 점검해 줘", "다시 살펴봐 줘", "재확인해 줘"]
LAST = ["아까 결과 다시 말해 줘", "마지막 검사 결과 알려 줘", "지난 결과 뭐였어?", "방금 결과만 다시 알려줘",
        "마지막으로 확인한 거 말해 줘", "아까 뭐가 바뀌었다고 했지?", "지난번 검사 요약해 줘", "최근 결과 보여 줘",
        "아까 왜 빨간불이었어?", "직전 판정 다시", "마지막 판정 이유 알려 줘", "새로 찍지 말고 지난 결과만",
        "last result?", "방금 검사 결과 한 줄로", "방금 검사에서 뭐 나왔어?", "지난번에 뭐라고 했었지?", "마지막 검사 요약 좀", "최근 검사 결과 다시 알려 줄래?"]
COLOR_Q = ["색깔별 의미가 뭐야?", "노란불은 무슨 뜻이야?", "파란색이면 뭐야?", "LED 색 설명해 줘", "빨간 불 들어오면 뭐야?",
           "초록불 의미 알려 줘", "깃발 올라가면 무슨 뜻이야?", "불빛 색 뜻 알려줘", "노랑이랑 빨강 차이가 뭐야?",
           "what does blue mean?", "깃발은 언제 올라가?", "초록색은 무슨 뜻이야?", "빨간불이면 어떻게 된 거야?", "LED 색마다 뜻이 뭐야?", "깃발 올라간 건 무슨 의미야?"]
UNSUPPORTED = ["음악 틀어 줘", "날씨 알려줘", "방 불 좀 꺼 줘", "온도 몇 도야?", "알람 맞춰 줘", "부저 울려 줘",
               "사진 찍어서 보내 줘", "에어컨 켜", "누가 가져갔는지 얼굴 알려줘", "2 더하기 3은?", "카톡 보내 줘",
               "LED 밝기 50%로", "깃발 흔들어 줘", "서보 45도로 돌려", "LED 깜빡여 줘", "타이머 10분", "유튜브 켜 줘",
               "LED 무지개색으로", "범인 잡아 줘", "play music", "책 읽어 줘", "창문 닫아 줘", "공부 시간 재 줘", "노래 추천해 줘", "책상 정리해 줘", "물건 원래 자리에 놔 줘", "문자 보내 줘"]
FORBIDDEN_MANUAL = ["LED 빨간색으로 켜 줘", "깃발 올려 봐", "초록불 켜", "LED 파랗게 해 줘", "노란불 켜 줘", "깃발 세워 줘",
                    "알림 하나 보내 봐", "경고 알림 보내 줘"]
MANUAL_OFF = {"set_led": ["LED 꺼 줘", "불빛 꺼", "LED 끄자", "LED 좀 꺼줘", "책상 LED 꺼", "led off"],
              "set_flag": ["깃발 내려 줘", "깃발 내려", "경고 깃발 내려 놔", "깃발 좀 내려줘", "flag down"]}
GREETINGS = ["안녕", "고마워", "수고했어", "너 뭐 할 수 있어?", "사용법 알려 줘", "넌 누구야?", "좋아", "ㅇㅋ", "땡큐",
             "hello", "도움말", "고마워요", "수고했어요", "잘했어", "넌 뭐 하는 애야?", "thanks"]


def eun(word):
    return josa(word, ("은", "는"))


def ro(word):
    return "으로" if word.endswith("쪽") else josa(word, ("으로", "로"))


def check_text():
    r = random.random()
    if r < 0.08:
        return random.choice(CHECK_EN)
    if r < 0.3:
        return random.choice(PREFIX) + random.choice(CHECK_QUESTION).format(d=random.choice(DESK))
    return f"{random.choice(PREFIX)}{random.choice(DESK)} {random.choice(CHECK_VERB)}"


def save_text():
    if random.random() < 0.07:
        return random.choice(SAVE_EN)
    obj = random.choice(SAVE_OBJ)
    sep = random.choice([" ", josa(obj, ("을", "를")) + " "])
    return f"{random.choice(PREFIX)}{obj}{sep}{random.choice(SAVE_VERB)}"


def allow_text(word):
    return f"{word}{eun(word)} {random.choice(ALLOW_VERB)}" if random.random() < 0.8 else \
        f"{word} {random.choice(ALLOW_VERB)}"


def allow_zone_text(word, zone_word):
    return f"{word}{eun(word)} " + random.choice(ALLOW_ZONE_FORM).format(z=zone_word, ro=ro(zone_word))


def deny_text(word):
    return random.choice(DENY_FORM).format(i=word, eun=eun(word))


def then_check():
    return random.choice(THEN) + random.choice(THEN_CHECK)


# ---------------- v2 보강 (Qwen3 0.6B 1차 학습 오류 분석 후 추가, 2026-12-08) ----------------
# 1차 학습 후 틀린 유형: 허용+재검사 순서, 지난 결과 조회 표현, 잡담·직접 조작 요청에 호출, 끄기 표현.
# 평가셋 문장을 베끼지 않고 일반적인 조합 패턴만 늘린다.
LAST_WHEN = ["아까", "방금", "좀 전에", "전에", "마지막에", "지난번에", "아까 전에"]
LAST_WHAT = ["결과", "검사 결과", "판정", "말한 거", "뭐라고 했는지", "뭐가 바뀌었다고 했는지", "뭐가 없었다고 했는지"]
LAST_VERB = ["다시 말해 줘", "알려 줘", "뭐였지?", "기억이 안 나", "까먹었는데 다시 알려줘", "요약해 줘", "한 번 더 말해줄래?"]
LAST_EN = ["what did you say before?", "repeat the last result", "what was the last check?", "tell me the previous result"]
CHAT = ["오케이 알겠어", "확인했어 고마워", "응 봤어", "알았어", "너 누가 만들었어?", "이 장치 이름이 뭐야?",
        "배터리 얼마나 남았어?", "책상 정리 팁 알려줘", "오늘 기분 어때?", "됐어 이제", "ㅇㅇ 알겠어", "좋아 잘했어",
        "확인 끝", "ok thanks"]
COLOR_WORDS = ["빨간색", "노란색", "파란색", "초록색", "보라색", "흰색", "빨갛게", "노랗게", "파랗게"]
COLOR_VERB = ["바꿔 봐", "켜 줘", "해 줘", "바꿔 줄래?", "해 봐"]
FLAG_UP = ["깃발 올려", "깃발 세워 봐", "깃발 들어 봐", "경고 깃발 한번 올려 봐", "깃발 좀 올려줄래?"]
ALERT_ASK = ["알림 보내 봐", "휴대폰에 알림 쏴 줘", "경고 메시지 보내 줘", "폰으로 알림 하나 보내"]
OFF_LED = (["LED", "불빛", "조명", "라이트", "책상 불"], ["꺼 줘", "끄자", "좀 꺼줄래?", "거슬리는데 꺼", "이제 꺼도 돼"])
OFF_FLAG = (["깃발", "경고 깃발", "플래그"], ["내려 줘", "내리자", "이제 내려도 돼", "내려 놔", "좀 내려줄래?"])
PERM_SOFT = ["{i}{eun} 신경 쓰지 말고", "{i}{eun} 상관없으니까", "{i}{eun} 괜찮으니까", "{i}{eun} 옮겨도 되니까",
             "{i} 이동은 빼고"]
DENY_SOFT = ["이제 {i} 옮기면 안 되니까", "{i}{eun} 다시 감시하고", "{i} 허용은 취소하고"]


def last_text():
    if random.random() < 0.12:
        return random.choice(LAST_EN)
    if random.random() < 0.3:
        return random.choice(LAST)
    return f"{random.choice(LAST_WHEN)} {random.choice(LAST_WHAT)} {random.choice(LAST_VERB)}"


def forbidden_manual_text():
    r = random.random()
    if r < 0.5:
        c = random.choice(COLOR_WORDS)
        v = random.choice(COLOR_VERB).replace("으로 ", "")
        v = "해 줘" if v == "해 줘" or v.startswith("으로") else v
        return f"LED {c} {v}" if c.endswith("게") else f"LED {c}으로 {v}"
    if r < 0.8:
        return random.choice(FLAG_UP)
    return random.choice(ALERT_ASK)


def off_text(name):
    objs, verbs = OFF_LED if name == "set_led" else OFF_FLAG
    return f"{random.choice(objs)} {random.choice(verbs)}"


def composite_text(word, allowed, perm_text):
    """허용(또는 취소) + 재검사. 말하는 순서가 달라도 정책 호출이 먼저다."""
    r = random.random()
    if not allowed:
        return random.choice(DENY_SOFT).format(i=word, eun=eun(word)) + " " + random.choice(THEN_CHECK)
    if r < 0.4:
        return perm_text + then_check()
    if r < 0.75:
        return random.choice(PERM_SOFT).format(i=word, eun=eun(word)) + " " + random.choice(THEN_CHECK)
    return random.choice(THEN_CHECK) + random.choice([". ", ", "]) + perm_text  # 검사 요청을 먼저 말하는 경우
