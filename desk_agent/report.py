"""도구 결과 → 한국어 보고 문장 (14주차 과제 8: 답변 문장은 도구 결과로 만든다).

학습 데이터 생성기와 MockLLM이 같은 문장 규칙을 쓴다.
"""
from .config import ITEM_KO, ZONE_KO

HOLD_KO = {
    "no_baseline": "아직 기준 상태가 없어서 판정할 수 없어요. 먼저 지금 상태를 기억하라고 말해 주세요.",
    "camera_error": "카메라 영상을 얻지 못해 판정을 보류했어요.",
    "too_dark": "조명이 너무 어두워 판정을 보류했어요. 불을 켠 뒤 다시 확인해 주세요.",
    "person_in_view": "손이나 몸이 화면을 가려 판정을 보류했어요. 책상에서 손을 뗀 뒤 다시 확인해 주세요.",
    "unstable_detection": "물건 검출이 흔들려 판정을 보류했어요. 다시 확인해 주세요.",
    "inconsistent_detection": "다시 찍은 결과가 달라 판정을 보류했어요. 잠시 후 다시 확인해 주세요.",
}

COLOR_KO = {"green": "초록", "red": "빨강", "blue": "파랑", "yellow": "노랑", "off": "꺼짐"}


def josa(word, pair):
    """받침 여부로 조사 선택: josa('책', ('이','가')) → '이'."""
    ch = word[-1]
    has = (ord(ch) - 0xAC00) % 28 != 0 if "가" <= ch <= "힣" else False
    return pair[0] if has else pair[1]


def item_ko(item):
    return ITEM_KO.get(item, item)


def describe_inspection(r):
    """검사 결과를 관측 사실 그대로 설명한다. 액션 결과는 포함하지 않는다."""
    if r.get("status") == "hold":
        return HOLD_KO.get(r.get("hold_reason"), "판정을 보류했어요.")
    parts = []
    for item in r.get("missing", []):
        k = item_ko(item)
        parts.append(f"{k}{josa(k, ('이', '가'))} 보이지 않아요")
    for m in r.get("moved", []):
        k = item_ko(m["item"])
        to = ZONE_KO[m["to"]]
        parts.append(f"{k}{josa(k, ('이', '가'))} {ZONE_KO[m['from']]}에서 {to}{josa(to, ('으로', '로'))} 옮겨졌어요")
    for m in r.get("allowed_moves", []):
        k = item_ko(m["item"])
        parts.append(f"{k} 이동은 허용된 이동이에요")
    if not r.get("missing") and not r.get("moved"):
        parts.append("물건은 기준과 같아요")
    touches = r.get("touch_events") or []
    if touches:
        parts.append(f"{touches[0]['time']}에 책상 흔들림이 있었어요" if len(touches) == 1
                     else f"책상 흔들림이 {len(touches)}번 있었어요 (처음 {touches[0]['time']})")
    elif (r.get("missing") or r.get("moved")) and r.get("confidence") == "camera_only":
        parts.append("책상 흔들림은 감지되지 않아 카메라로만 확인했어요")
    if r.get("new"):
        parts.append("새 물건: " + ", ".join(item_ko(i) for i in r["new"]))
    return ". ".join(parts) + "."


def describe_actions(led=None, flag=None, alert=None, failures=()):
    parts = []
    if led:
        parts.append(f"LED를 {COLOR_KO[led]}으로 켰어요" if led != "off" else "LED를 껐어요")
    if flag is True:
        parts.append("경고 깃발을 올렸어요")
    elif flag is False:
        parts.append("깃발은 내려 두었어요")
    if alert:
        parts.append("휴대폰으로 알림을 보냈어요")
    for f in failures:
        parts.append(f)
    return (". ".join(parts) + ".") if parts else ""


def short_alert(result, shock=False, limit=80):
    """휴대폰 알림용 짧은 문장: 문장 단위로 붙이다가 limit를 넘기기 전에 멈춘다 (단어 중간에서 자르지 않음)."""
    sentences = (["자리 비운 사이 큰 충격이 있었어요."] if shock else []) + \
        [x.strip() + "." for x in describe_inspection(result).split(".") if x.strip()]
    out = ""
    for sentence in sentences:
        nxt = (out + " " + sentence).strip()
        if len(nxt) > limit:
            break
        out = nxt
    return out or sentences[0][:limit]
