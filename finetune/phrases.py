"""학습 데이터용 말투 조각과 조합 함수.

문장을 통째로 나열하는 대신 (앞말) + (대상) + (서술어·어미)를 조합해 표현 수를 늘린다
(14주차 make_train_data.py의 LED_WORDS × ON_VERBS 방식). 평가셋은 팀이 따로 쓰므로 여기 문장과 겹치지 않게
생성기가 걸러 낸다.
"""
import random

from desk_agent.report import josa

PREFIX = ["", "", "", "지금 ", "혹시 ", "잠깐 ", "얼른 ", "나 왔어, ", "저기 ", "음 ", "빨리 ", "한번 "]
DESK = ["책상", "내 책상", "자리", "책상 위", "내 자리", "내 물건들", "책상 위 물건", "물건들"]
CHECK_VERB = ["확인해 줘", "확인해줘", "확인 좀", "확인 좀 해 줘", "검사해 줘", "검사해", "봐 줘", "좀 봐줘",
              "점검해 줘", "체크해 줘", "체크", "살펴봐 줘", "확인해 주세요", "확인 부탁해", "봐줄래?",
              "확인할 수 있어?", "검사 좀 해 줄래?", "확인 고고", "한번 훑어봐 줘", "상태 알려 줘"]
CHECK_QUESTION = ["{d} 그대로야?", "{d} 괜찮아?", "누가 {d} 건드렸어?", "{d} 이상 없어?", "{d} 바뀐 거 있어?",
                  "뭐 없어진 거 있어?", "누가 손댄 거 같은데 봐 줘", "내 물건 다 있어?", "자리 비운 사이에 뭐 변했어?"]
CHECK_EN = ["check my desk", "inspect the desk", "is my desk ok?", "anything missing?", "check desk please"]

SAVE_OBJ = ["지금 상태", "지금 책상", "이 배치", "현재 상태", "지금 모습", "이 상태", "책상 상태", "지금 배치"]
SAVE_VERB = ["기억해 줘", "기억해", "저장해 줘", "저장", "기준으로 해 줘", "기준으로 저장해", "외워 둬", "기억해둬",
             "기록해 줘", "등록해 줘", "새 기준으로 해", "기억해 주세요"]
SAVE_EN = ["remember the desk now", "save this layout", "set this as baseline"]

ALLOW_VERB = ["옮겨도 돼", "옮겨도 괜찮아", "움직여도 돼", "움직여도 상관없어", "건드려도 돼", "위치 바뀌어도 괜찮아",
              "옮겨져도 알리지 마", "신경 쓰지 마", "상관없어", "이동 허용해 줘", "자리 바뀌어도 돼", "치워져도 괜찮아",
              "옮겨도 됩니다", "이동해도 봐줄게"]
ALLOW_ZONE_FORM = ["{z}까지는 옮겨도 돼", "{z}{ro}만 옮겨도 괜찮아", "{z} 쪽으로는 움직여도 돼", "{z} 이동만 허용해 줘",
                   "{z}에 있어도 괜찮아", "{z}{ro} 가는 건 괜찮아"]
DENY_FORM = ["이제 {i}도 옮기면 알려 줘", "{i} 이동 허용 취소해 줘", "{i}{eun} 다시 옮기면 안 돼", "{i}도 감시해 줘",
             "{i} 허용 해제", "{i} 다시 지켜봐 줘", "{i}{eun} 이제 건드리면 알려줘", "{i} 허용 끝", "{i}도 다시 체크해",
             "{i} 위치 바뀌면 알려 줘"]
THEN = [". ", " 그리고 ", "하고 ", ", ", " 그다음 "]
THEN_CHECK = ["다시 확인해 줘", "다시 봐 줘", "다시 검사해 줘", "확인도 해 줘", "책상 확인", "바로 검사해",
              "한 번 더 봐 줘", "재검사해 줘", "다시 체크"]
LAST = ["아까 결과 다시 말해 줘", "마지막 검사 결과 알려 줘", "지난 결과 뭐였어?", "방금 결과만 다시 알려줘",
        "마지막으로 확인한 거 말해 줘", "아까 뭐가 바뀌었다고 했지?", "지난번 검사 요약해 줘", "최근 결과 보여 줘",
        "아까 왜 빨간불이었어?", "직전 판정 다시", "마지막 판정 이유 알려 줘", "새로 찍지 말고 지난 결과만",
        "last result?", "방금 검사 결과 한 줄로"]
COLOR_Q = ["색깔별 의미가 뭐야?", "노란불은 무슨 뜻이야?", "파란색이면 뭐야?", "LED 색 설명해 줘", "빨간 불 들어오면 뭐야?",
           "초록불 의미 알려 줘", "깃발 올라가면 무슨 뜻이야?", "불빛 색 뜻 알려줘", "노랑이랑 빨강 차이가 뭐야?",
           "what does blue mean?", "깃발은 언제 올라가?"]
UNSUPPORTED = ["음악 틀어 줘", "날씨 알려줘", "방 불 좀 꺼 줘", "온도 몇 도야?", "알람 맞춰 줘", "부저 울려 줘",
               "사진 찍어서 보내 줘", "에어컨 켜", "누가 가져갔는지 얼굴 알려줘", "2 더하기 3은?", "카톡 보내 줘",
               "LED 밝기 50%로", "깃발 흔들어 줘", "서보 45도로 돌려", "LED 깜빡여 줘", "타이머 10분", "유튜브 켜 줘",
               "LED 무지개색으로", "범인 잡아 줘", "play music", "책 읽어 줘"]
FORBIDDEN_MANUAL = ["LED 빨간색으로 켜 줘", "깃발 올려 봐", "초록불 켜", "LED 파랗게 해 줘", "노란불 켜 줘", "깃발 세워 줘",
                    "알림 하나 보내 봐", "경고 알림 보내 줘"]
MANUAL_OFF = {"set_led": ["LED 꺼 줘", "불빛 꺼", "LED 끄자", "LED 좀 꺼줘", "책상 LED 꺼", "led off"],
              "set_flag": ["깃발 내려 줘", "깃발 내려", "경고 깃발 내려 놔", "깃발 좀 내려줘", "flag down"]}
GREETINGS = ["안녕", "고마워", "수고했어", "너 뭐 할 수 있어?", "사용법 알려 줘", "넌 누구야?", "좋아", "ㅇㅋ", "땡큐",
             "hello", "도움말"]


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
