"""
채널별 공통 규칙 모음.
scrape_menu.py가 만든 raw OCR 결과를 merge_archive.py가 정규화할 때 사용한다.
"""

import math
import os
import re
from datetime import date, datetime, timedelta, timezone

DINNER_KEYWORDS = ["석식", "저녁"]

DATE_PATTERN = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
MMDD_PATTERN = re.compile(r"^\d{2}-\d{2}$")

KST = timezone(timedelta(hours=9))

# 수동 실행 시 '오늘'을 바꿔 끼우는 환경변수 (예: 2026-11-30).
# 주말에 다음 주 식단표가 먼저 올라온 경우, 월요일 정기 실행을 기다리지 않고
# 다음 주 날짜를 기준으로 미리 수집할 때 쓴다. 비어 있으면 실제 현재 시각을 쓴다.
REFERENCE_DATE_ENV = "MENU_REFERENCE_DATE"


def now_kst() -> datetime:
    """파이프라인이 '오늘'로 볼 시각(KST). MENU_REFERENCE_DATE가 있으면 그 날 12:00."""
    raw = (os.environ.get(REFERENCE_DATE_ENV) or "").strip()
    if raw:
        try:
            d = datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            raise SystemExit(f"{REFERENCE_DATE_ENV} 형식 오류: {raw!r} (예: 2026-11-30)")
        return d.replace(hour=12, tzinfo=KST)
    return datetime.now(KST)


def extract_month_day(day: dict):
    """day 딕셔너리에서 (month, dom) 튜플을 뽑아낸다. 실패 시 None."""
    raw_date = (day.get("date") or "").strip()
    if MMDD_PATTERN.match(raw_date):
        m, d = raw_date.split("-")
        return int(m), int(d)

    label = day.get("day_label", "")
    m = DATE_PATTERN.search(label)
    if m:
        return int(m.group(1)), int(m.group(2))

    return None


def resolve_date(month: int, dom: int, now: datetime = None):
    """연도가 없는 (월, 일)을 기준일에 가장 가까운 연도의 date로 확정한다. 없는 날짜면 None.

    식단표에는 연도가 적혀 있지 않다. 실행 연도를 그대로 붙이면 12월 마지막 주
    식단표의 '1월 1일'이 1년 전 날짜(2026-01-01)로 저장된다(2026-12-28 확인).
    """
    today = (now or now_kst()).date()
    candidates = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            candidates.append(date(year, month, dom))
        except ValueError:
            continue
    # 실제 있는 날짜라면 가장 가까운 연도와의 차이는 최대 반년이다. 그보다 멀면
    # 그해에 없는 날짜(평년의 2월 29일)를 잘못 읽은 것이므로 버린다.
    candidates = [d for d in candidates if abs((d - today).days) <= 183]
    return min(candidates, key=lambda d: abs((d - today).days), default=None)


def current_week_weekdays(now: datetime = None):
    """오늘(KST) 기준 이번 주 월~금 날짜(date 객체) 리스트를 반환한다.

    최신 게시글이 공지/안내 이미지라 여러 후보를 순회해야 할 때, 각 후보의
    OCR 결과가 '이번 주' 식단표가 맞는지 검증하는 기준으로 사용한다.
    """
    now = now or now_kst()
    monday = now.date() - timedelta(days=now.weekday())
    return [monday + timedelta(days=i) for i in range(5)]


def menu_matches_current_week(menu_json: dict, now: datetime = None) -> bool:
    """OCR 결과(menu_json)의 days 중 하나라도 이번 주 날짜(월~금)와
    (월, 일)이 일치하면 True. days가 비어있거나 날짜를 하나도 못 뽑으면 False.

    식단표에는 연도가 없어 (월, 일)만 비교한다. 실제 연도는 저장할 때
    resolve_date가 기준일에 가장 가까운 연도로 확정한다.
    """
    days = menu_json.get("days") or []
    if not days:
        return False

    week_md = {(d.month, d.day) for d in current_week_weekdays(now)}
    for day in days:
        md = extract_month_day(day)
        if md is not None and md in week_md:
            return True
    return False

# 채널마다 표 양식이 고정되어 있어(관리자가 매주 같은 틀에 메뉴만 교체),
# 그룹명만으로는 중식/석식이 구분 안 되는 경우를 여기서 명시적으로 처리한다.
CHANNEL_DINNER_GROUP_OVERRIDE = {
    "rdb_center": {"일반식"},
}

# 요일별로 석식을 운영하지 않는 채널 (0=월 ... 4=금).
# 경기R&DB센터는 금요일 석식을 운영하지 않는다. 그런데 표의 금요일 석식 칸은 비어 있어서
# OCR이 바로 아래 Take Out 행을 석식 메뉴로 잘못 읽는 일이 있었다(2026-11-13).
# 그래서 이 요일은 OCR 결과와 상관없이 석식을 '미운영'으로 고정한다.
CHANNEL_NO_DINNER_WEEKDAYS = {
    "rdb_center": {4},
}

NO_DINNER_GROUPS = [{"group_name": "석식", "items": ["미운영"]}]

# 채널별로 특정 그룹에서 매번 잘못 섞여 들어오는 항목을 제외 처리.
CHANNEL_GROUP_ITEM_EXCLUDE = {
    "rdb_center": {
        "음료": {"현미밥"},
    },
}

# ---------------------------------------------------------------------------
# 그룹명 정리 규칙
# ---------------------------------------------------------------------------
# 표의 세로 병합 셀 머리말("정성이 가득한 점심 (11:30~13:10)" 등)이 그룹명에
# 통째로 딸려 들어와 화면이 지저분해진다. 게다가 OCR이 매주 조금씩 다르게
# 읽어서, 나노기술원 한 채널에서만 그룹명이 20종류 넘게 생겼다
# ('A코너', '점심 A코너', 'A코너 (정성이 가득한 점심 11:30~13:10)' ...).
#
# 그래서 표시용 이름은 OCR 결과를 그대로 쓰지 않고 여기서 확정한다.
# 위에서부터 순서대로 검사해 처음 걸리는 규칙의 이름으로 바꾼다.
# 어느 규칙에도 안 걸리면 OCR이 읽은 이름을 그대로 둔다(예: 공휴일 '안내').
CHANNEL_GROUP_RENAME = {
    # 2026-11-30~ 경과원 새 위탁업체 양식: 'A 코너 일반식' / 'B 코너 일품식' /
    # '플러스바'(샐러드·후식·100%현미밥&비빔고추장&참기름 세 줄).
    # 이전 업체 그룹명('중식 일반식', '플러스코너', '비빔코너' 등)과는 겹치지 않게
    # 패턴을 좁혀 두었다(과거 기록을 normalize_archive로 다시 정리해도 안 바뀜).
    "gbsa": [
        (re.compile(r"A\s*코너"), "A코너"),
        (re.compile(r"B\s*코너"), "B코너"),
        # '샐러드코너'(이전 업체, 2026-07)와 겹치지 않도록 '샐러드'는 단독일 때만 잡는다.
        (re.compile(r"플러스\s*바|^\s*샐러드\s*$|후식|현미밥"), "플러스바"),
    ],
    "nano_gaeram": [
        (re.compile(r"A\s*코너"), "A코너"),
        (re.compile(r"B\s*코너"), "B코너"),
        (re.compile(r"석식|저녁"), "석식"),
        (re.compile(r"PLUS|플러스", re.IGNORECASE), "PLUS"),
        # 위 규칙에 안 걸리는 뭉뚱그린 '점심' 그룹(드물게 OCR이 코너 구분을
        # 못 읽은 주)은 다른 채널과 표기를 맞춰 '중식'으로 둔다.
        (re.compile(r"점심"), "중식"),
    ],
}

# ---------------------------------------------------------------------------
# 병합된 그룹 분리 규칙
# ---------------------------------------------------------------------------
# 표에서 세로로 맞붙은 두 행을 OCR이 한 그룹으로 합쳐 읽는 경우가 있다.
# 나노기술원은 'PLUS(그린샐러드/후식차)' 행과 그 아래 '석식' 행이 한 덩어리로
# 읽혀서, 석식 메뉴가 통째로 중식 쪽에 붙거나 그 반대가 된다.
#   예) 'PLUS 하루를 마무리 하는 저녁 (17:30 ~ 18:30)'
#       -> ['그린샐러드/후식차', '계란볶음밥', '야채짬뽕국물', ...]
#
# name_keywords가 그룹명에 전부 들어 있을 때만, 앞쪽(head)에 연속으로 등장하는
# head_item_pattern 항목들을 떼어내 별도 그룹으로 분리한다.
# "앞에서부터 연속으로"만 보는 이유는, 석식 메뉴에 우연히 샐러드가 끼어 있어도
# 엉뚱하게 끌려오지 않게 하기 위해서다.
CHANNEL_GROUP_SPLIT = {
    "nano_gaeram": [
        {
            "name_keywords": ["PLUS", "저녁"],
            "head_name": "PLUS",
            "head_item_pattern": re.compile(r"샐러드|후식차|숭늉"),
            "tail_name": "석식",
        },
    ],
}

# 메뉴가 아닌 장식 문구(요일 칸 상단 배지)를 항목에서 뺀다. 항목 전체가 일치할 때만.
# 경과원 새 업체 식단표: 'OPEN', '탕데이(Tang Day)', '덮밥데이', '누들데이' 등.
# ('오픈떡'처럼 메뉴 이름 일부로 쓰인 경우는 전체 일치가 아니므로 남는다.)
CHANNEL_DECORATION_ITEM = {
    "gbsa": re.compile(
        r"^\s*(OPEN|오픈|[가-힣]{1,6}\s*데이|[A-Za-z]+\s*Day)\s*(\([^)]*\))?\s*$",
        re.IGNORECASE,
    ),
}

# 이름이 같은 그룹을 하나로 합치는 채널. 경과원 플러스바는 표에서 샐러드/후식/현미밥
# 세 줄로 나뉘어 있어 OCR이 그룹을 여러 개로 돌려주므로 하나로 묶는다.
CHANNEL_MERGE_SAME_NAME_GROUPS = {"gbsa"}

# 이 날짜(포함)부터 석식을 운영하지 않는 채널. 날짜를 두는 이유는 이전 업체 시절
# 석식 기록을 normalize_archive로 다시 정리해도 지워지지 않게 하기 위해서다.
# 2026-11-30 경과원 새 위탁업체는 석식 미운영(식단표에 석식 행 없음).
CHANNEL_NO_DINNER_FROM = {
    "gbsa": "2026-11-30",
}

# 채널별 OCR 추가 안내. 표 양식이 고정이라 그룹명과 제외할 문구를 미리 알려준다.
CHANNEL_OCR_HINTS = {
    "gbsa": (
        "이 식단표의 행 구분은 'A 코너 일반식', 'B 코너 일품식', '플러스바'(샐러드/후식 행과 "
        "'100%현미밥 & 비빔고추장 & 참기름' 행)입니다. group_name은 각각 'A코너', 'B코너', "
        "'플러스바'로 쓰고, 플러스바의 여러 행은 한 그룹의 items로 모으세요. "
        "여러 요일에 걸친 행(예: 100%현미밥 & 비빔고추장 & 참기름)은 해당 요일마다 넣으세요. "
        "요일 칸 위쪽의 'OPEN', '탕데이', '덮밥데이', '누들데이' 같은 장식 문구는 메뉴가 아니므로 "
        "items에 넣지 마세요. 메뉴 칸 안의 '소고기: 호주산' 같은 원산지 표기도 메뉴가 아니므로 "
        "items에 넣지 마세요. 원산지·기타 안내사항은 notice에만 적으세요. "
        "두 코너 칸이 세로로 합쳐진 요일은 위쪽 절반을 A코너, 아래쪽 절반을 B코너로 나누세요."
    ),
}

# 표의 빈 칸이 '-', '–', '.' 같은 찌꺼기 항목으로 읽히는 경우를 걸러낸다.
PLACEHOLDER_ITEM = re.compile(r"^[\s\-\u2013\u2014~.,/]*$")

# 메뉴 칸 아래의 원산지 표기('소고기: 호주산', '쭈꾸미: 베트남')가 메뉴로 읽힌 것을 걸러낸다
# (2026-12-28 주간 경과원). 항목 전체가 '재료: 원산지' 모양일 때만 지우므로
# '베트남쌀국수'나 '돈육김치찜(국내산)' 같은 메뉴는 남는다.
_ORIGIN = (
    r"(?:[가-힣]{1,6}산|국내|수입|호주|미국|중국|베트남|태국|러시아|브라질|칠레|페루|"
    r"노르웨이|스페인|캐나다|뉴질랜드|인도네시아|인도|원양)"
)
_ORIGIN_LABEL = rf"[^::,/]{{1,15}}[::]\s*{_ORIGIN}(?:\s*[,/]\s*{_ORIGIN})*"
ORIGIN_LABEL_ITEM = re.compile(rf"^\W*{_ORIGIN_LABEL}(?:\s*[,/]\s*{_ORIGIN_LABEL})*\W*$")


def split_merged_groups(channel_name, group_name, items):
    """합쳐 읽힌 그룹을 (그룹명, 항목들) 리스트로 쪼갠다. 해당 없으면 원본 1개."""
    for rule in CHANNEL_GROUP_SPLIT.get(channel_name, []):
        name_upper = (group_name or "").upper()
        if not all(kw.upper() in name_upper for kw in rule["name_keywords"]):
            continue

        pattern = rule["head_item_pattern"]
        head = []
        for item in items:
            if not pattern.search(item or ""):
                break
            head.append(item)
        tail = items[len(head):]

        # 한쪽이 비면 분리 근거가 없는 것이므로 건드리지 않는다.
        if not head or not tail:
            continue

        return [(rule["head_name"], head), (rule["tail_name"], tail)]

    return [(group_name, items)]


def display_group_name(channel_name, group_name):
    for pattern, replacement in CHANNEL_GROUP_RENAME.get(channel_name, []):
        if pattern.search(group_name or ""):
            return replacement
    return group_name


def normalize_groups(channel_name, group_name, items):
    """OCR 그룹 하나를 화면에 쓸 (그룹명, 항목들) 리스트로 정리한다.

    분리 -> 이름 확정 -> 찌꺼기·원산지 항목 제거 순으로 처리한다.
    """
    normalized = []
    decoration = CHANNEL_DECORATION_ITEM.get(channel_name)
    for name, group_items in split_merged_groups(channel_name, group_name, items):
        clean_items = [
            it for it in group_items
            if not PLACEHOLDER_ITEM.match(it or "") and not ORIGIN_LABEL_ITEM.match(it or "")
        ]
        if decoration:
            clean_items = [it for it in clean_items if not decoration.match(it or "")]
        # 항목이 비어도 그룹 자체는 지우지 않는다. 원래 비어 있던 그룹(공휴일 등)을
        # 조용히 없애면 기존 화면과 달라지므로, 찌꺼기 항목만 걷어낸다.
        normalized.append((display_group_name(channel_name, name), clean_items))
    return normalized


# 아코디언에 표시할 건물/구내식당 이름 고정 (OCR/스크래핑 label과 무관).
DISPLAY_LABEL_OVERRIDE = {
    "nano_gaeram": "한국나노기술원 구내식당",
}

BUILDING_ICON = {
    "gbsa": "🏢",
    "rdb_center": "🏬",
    "nano_gaeram": "🔬",
}


def classify_meal_type(channel_name, group_name):
    name = (group_name or "").strip()
    override_set = CHANNEL_DINNER_GROUP_OVERRIDE.get(channel_name, set())
    if name in override_set:
        return "dinner"
    if any(k in name for k in DINNER_KEYWORDS):
        return "dinner"
    return "lunch"


def filter_excluded_items(channel_name, group_name, items):
    exclude_set = CHANNEL_GROUP_ITEM_EXCLUDE.get(channel_name, {}).get(group_name, set())
    if not exclude_set:
        return items
    return [it for it in items if it not in exclude_set]


def merge_same_name_groups(groups):
    """같은 이름의 그룹을 처음 나온 순서대로 하나로 합친다(중복 항목은 한 번만)."""
    merged, index = [], {}
    for g in groups:
        name = g.get("group_name")
        if name in index:
            target = merged[index[name]]["items"]
            target.extend(it for it in g.get("items", []) if it not in target)
        else:
            index[name] = len(merged)
            merged.append(dict(g, items=list(g.get("items", []))))
    return merged


def apply_day_rules(channel_name, day_date, lunch_groups, dinner_groups):
    """날짜(date)가 정해진 뒤 적용하는 채널별 요일 규칙. (lunch, dinner)를 돌려준다."""
    if channel_name in CHANNEL_MERGE_SAME_NAME_GROUPS:
        lunch_groups = merge_same_name_groups(lunch_groups)
        dinner_groups = merge_same_name_groups(dinner_groups)
    no_dinner_from = CHANNEL_NO_DINNER_FROM.get(channel_name)
    if (
        day_date.weekday() in CHANNEL_NO_DINNER_WEEKDAYS.get(channel_name, set())
        or (no_dinner_from and day_date.isoformat() >= no_dinner_from)
    ):
        return lunch_groups, [dict(g, items=list(g["items"])) for g in NO_DINNER_GROUPS]
    return lunch_groups, dinner_groups


# ---------------------------------------------------------------------------
# 임시 운영 기간 (식단표 대신 안내문 + 고정 메뉴를 보여주는 기간)
# ---------------------------------------------------------------------------
# 구내식당 위탁업체 교체, 공사 등으로 식단표가 게시되지 않는 기간을 지정한다.
# 이 기간의 날짜는 OCR 결과와 관계없이 아래 내용으로 고정되며,
# 재시도 워크플로우도 '데이터 완료'로 간주해 불필요하게 OCR을 돌리지 않는다.
#
# 2026-11-23 ~ 11-27: 경기도경제과학진흥원 구내식당 위탁업체 계약 종료(11-20)
# -> 새 업체 운영 시작(11-30) 전까지 푸드트럭 운영 (본관동 전면 광장, 11:00~14:00).
# 푸드트럭 메뉴 구매 후 B1F 구내식당에서 취식 가능.
#
# 항목 설명:
#   start / end    : 적용 기간 (양 끝 포함, 'YYYY-MM-DD')
#   layout         : 'list'면 메뉴를 번호 매긴 한 줄 목록으로 간결하게 표시
#   notice         : 화면 상단 안내 카드 (icon, title, subtitle[줄 목록], info[아이콘/라벨/내용], footnote)
#   lunch_groups   : 중식 칸에 보여줄 그룹 목록. 그룹에 'dates'를 넣으면
#                    그 날짜에만 표시한다(예: 일부 날짜만 오는 푸드트럭).
#                    'tag'를 넣으면 그 줄 오른쪽에 작은 꼬리표로 표시한다.
#   dinner_groups  : 석식 칸에 보여줄 그룹 목록 (형식 동일)
CHANNEL_SPECIAL_PERIODS = {
    "gbsa": [
        {
            "start": "2026-11-23",
            "end": "2026-11-27",
            # 'list' = 코너별 카드 대신 번호 매긴 한 줄 목록으로 간결하게 표시(푸드트럭용)
            "layout": "list",
            "notice": {
                "icon": "local_shipping",
                "title": "오늘 점심은 푸드트럭!",
                "subtitle": ["구내식당 재정비 기간", "11.30.(월) 새 구내식당 오픈"],
                "info": [
                    {"icon": "schedule", "label": "시간", "text": "11:00 ~ 14:00"},
                    {"icon": "location_on", "label": "장소", "text": "경과원 본관동 전면 광장"},
                    {"icon": "restaurant", "label": "취식", "text": "구매 후 B1F 구내식당 이용"},
                ],
                "footnote": "시간 및 메뉴는 운영 상황에 따라 변경될 수 있습니다.",
            },
            "lunch_groups": [
                {"group_name": "푸드트럭 1", "items": ["순대", "떡볶이", "어묵"]},
                {"group_name": "푸드트럭 2", "items": ["뉴욕핫도그"]},
                {"group_name": "푸드트럭 3", "items": ["부타동", "규동", "제육덮밥", "통모짜튀김"]},
                {
                    "group_name": "푸드트럭 4",
                    "items": ["필리스테이크", "감자튀김"],
                    "dates": ["2026-11-23", "2026-11-24", "2026-11-25"],
                    "tag": "~11/25(수)",
                },
            ],
            "dinner_groups": [
                {"group_name": "석식", "items": ["석식은 운영하지 않습니다"]},
            ],
        },
    ],
}


def special_period_for(channel_name, date_iso):
    """해당 채널·날짜에 적용되는 임시 운영 기간 설정을 돌려준다. 없으면 None."""
    for period in CHANNEL_SPECIAL_PERIODS.get(channel_name, []):
        if period["start"] <= date_iso <= period["end"]:
            return period
    return None


def special_period_dates(channel_name):
    """채널의 임시 운영 기간에 속하는 평일(월~금) 날짜(date 객체) 목록."""
    result = []
    for period in CHANNEL_SPECIAL_PERIODS.get(channel_name, []):
        d = datetime.strptime(period["start"], "%Y-%m-%d").date()
        end = datetime.strptime(period["end"], "%Y-%m-%d").date()
        while d <= end:
            if d.weekday() < 5:
                result.append(d)
            d += timedelta(days=1)
    return result


def special_period_groups(period, key, date_iso):
    """period[key]의 그룹 중 date_iso에 해당하는 것만 (group_name, items) 형태로 복사한다."""
    groups = []
    for g in period.get(key, []):
        if g.get("dates") and date_iso not in g["dates"]:
            continue
        group = {"group_name": g["group_name"], "items": list(g["items"])}
        if g.get("tag"):
            group["tag"] = g["tag"]
        groups.append(group)
    return groups


def display_label(channel_name, fallback_label):
    return DISPLAY_LABEL_OVERRIDE.get(channel_name, fallback_label)


# ---------------------------------------------------------------------------
# 누락 행 점검 (OCR이 표의 한 행을 통째로 빠뜨리는 경우)
# ---------------------------------------------------------------------------
# 2026-11-09 경기도경제과학진흥원 월요일 칸에서 '중식 일반식' 행이 통째로 빠진 채
# 읽혔다(나머지 4일은 정상). 같은 주 표에서 대부분의 요일에 있는 중식 그룹이
# 특정 요일에만 없으면 OCR 누락으로 의심한다.
#
# 석식은 요일별로 운영하지 않는 날(예: 금요일 석식 없음)이 실제로 있어
# 오탐이 많으므로 점검 대상에서 뺀다. (2026-10~11월 아카이브로 검증: 중식만
# 점검하면 의심 판정은 이번 사례 1건뿐이었다.)
MISSING_GROUP_MIN_DAYS = 3
MISSING_GROUP_RATIO = 0.6

# 이 표현이 항목에 있으면 휴무/미운영일이므로 누락 점검에서 제외한다.
NON_SERVICE_ITEM = re.compile(r"휴무|휴일|공휴일|대체|미운영|운영\s*안")


def is_non_service_day(lunch_groups_items) -> bool:
    """중식 그룹들의 항목 문구가 휴무/미운영을 뜻하면 True."""
    for items in lunch_groups_items:
        if any(NON_SERVICE_ITEM.search(it or "") for it in items):
            return True
    return False


def find_days_missing_groups(day_group_names: dict) -> dict:
    """{날짜키: {중식 그룹명 집합}} -> {날짜키: [누락 의심 그룹명]}.

    같은 주 요일의 60% 이상(최소 3일)에 있는 그룹이 어떤 요일에 없으면 그 요일의
    누락으로 본다. 그룹명이 하나도 없는 요일(휴무 등)은 호출 측에서 미리 뺀다.
    """
    n = len(day_group_names)
    if n < MISSING_GROUP_MIN_DAYS:
        return {}

    counts = {}
    for names in day_group_names.values():
        for name in names:
            counts[name] = counts.get(name, 0) + 1

    threshold = max(MISSING_GROUP_MIN_DAYS, math.ceil(MISSING_GROUP_RATIO * n))
    expected = {name for name, c in counts.items() if c >= threshold}

    result = {}
    for key, names in day_group_names.items():
        missing = sorted(expected - set(names))
        if missing:
            result[key] = missing
    return result


def find_missing_groups_in_menu(menu_json: dict, channel_name: str) -> dict:
    """OCR 결과(menu_json)에서 누락이 의심되는 (요일 라벨 -> 그룹명 목록)을 찾는다."""
    day_group_names = {}
    for idx, day in enumerate(menu_json.get("days") or []):
        names, items_per_group = set(), []
        for g in day.get("menu_groups", []):
            for name, items in normalize_groups(
                channel_name, g.get("group_name", ""), g.get("items", [])
            ):
                if classify_meal_type(channel_name, name) == "lunch":
                    names.add(name)
                    items_per_group.append(items)
        if not names or is_non_service_day(items_per_group):
            continue
        day_group_names[day.get("day_label") or f"day{idx}"] = names
    return find_days_missing_groups(day_group_names)


def find_archive_days_missing_groups(days: dict, date_isos) -> dict:
    """아카이브의 channel['days']에서 date_isos(해당 주 날짜들)만 골라 누락 의심 날짜를 찾는다.

    휴일/'정보 없음'/이미 재확인한(rechecked) 날은 제외하고, 의심 날짜 -> 그룹명 목록을 돌려준다.
    """
    day_group_names = {}
    for iso in date_isos:
        day = days.get(iso)
        if not day or day.get("is_holiday") or day.get("no_data") or day.get("special"):
            continue  # 공휴일/정보 없음/임시 운영 기간(푸드트럭 등)은 점검 대상 아님
        groups = day.get("lunch_groups") or []
        if not groups or is_non_service_day([g.get("items", []) for g in groups]):
            continue
        day_group_names[iso] = {g.get("group_name") for g in groups}

    suspects = find_days_missing_groups(day_group_names)
    return {iso: m for iso, m in suspects.items() if not days[iso].get("rechecked")}
