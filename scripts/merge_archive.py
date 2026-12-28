"""
[5단계] 아카이브 병합 스크립트

이번 실행에서 OCR로 얻은 이번 주 메뉴(output/data/menu_final.json)를
누적 아카이브(data/archive.json, 저장소에 커밋되어 계속 쌓임)에 병합한다.

병합 시:
- 채널별 예외 규칙(rules.py) 적용 — 중식/석식 분류, 특정 항목 제외, 표시 이름 고정
- 대한민국 공휴일 여부 판정(holiday_utils.py) — 공휴일이면 메뉴 대신 공휴일명을 저장
- 마지막에 모든 채널에 공휴일을 일괄 적용(apply_public_holidays) — 식단표에 그 날짜가
  없거나 메뉴가 올라와 있어도 공휴일이면 공휴일 안내가 뜬다

data/archive.json은 output/ 밖에 있어 .gitignore에 안 걸리고, 워크플로우가
매 실행 후 이 파일을 저장소에 커밋해서 다음 실행에서도 이어서 누적된다.
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import rules
import holiday_utils

OUTPUT_DATA_DIR = Path(__file__).parent.parent / "output" / "data"
ARCHIVE_PATH = Path(__file__).parent.parent / "data" / "archive.json"

KST = timezone(timedelta(hours=9))
WEEKDAY_KR = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]


def load_archive() -> dict:
    if ARCHIVE_PATH.exists():
        try:
            return json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[merge_archive] 기존 아카이브 로드 실패({e}), 새로 시작합니다.")
            return {}
    return {}


def save_archive(archive: dict):
    ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")


def build_day_entry(day: dict, channel_name: str, now: datetime, holidays: dict, rechecked: bool = False):
    md = rules.extract_month_day(day)
    if md is None:
        return None
    d = rules.resolve_date(*md, now)
    if d is None:
        return None
    date_iso = d.isoformat()

    lunch_groups, dinner_groups = [], []
    for g in day.get("menu_groups", []):
        # OCR 그룹 하나가 실제로는 두 행(예: PLUS + 석식)일 수 있으므로 먼저 정리한다.
        for group_name, raw_items in rules.normalize_groups(
            channel_name, g.get("group_name", ""), g.get("items", [])
        ):
            bucket = rules.classify_meal_type(channel_name, group_name)
            items = rules.filter_excluded_items(channel_name, group_name, raw_items)
            target = dinner_groups if bucket == "dinner" else lunch_groups
            target.append({"group_name": group_name, "items": items})

    lunch_groups, dinner_groups = rules.apply_day_rules(channel_name, d, lunch_groups, dinner_groups)

    holiday_name = holidays.get(date_iso)

    entry = {
        "date": date_iso,
        "weekday_label": WEEKDAY_KR[d.weekday()],
        "is_holiday": holiday_name is not None,
        "holiday_name": holiday_name,
        "lunch_groups": lunch_groups,
        "dinner_groups": dinner_groups,
    }
    if rechecked:
        # 누락 의심으로 한 번 더 읽어본 결과. check_week_complete가 같은 이유로
        # 이 날짜를 다시 '미완료'로 판정해 재시도를 반복하지 않게 하는 표시.
        entry["rechecked"] = True
    return entry


def empty_day_entry(d: date, holiday_name: str = None) -> dict:
    """메뉴가 없는 날짜의 자리표시. 공휴일명이 있으면 공휴일로 표시된다."""
    return {
        "date": d.isoformat(),
        "weekday_label": WEEKDAY_KR[d.weekday()],
        "is_holiday": holiday_name is not None,
        "holiday_name": holiday_name,
        "lunch_groups": [],
        "dinner_groups": [],
        "no_data": True,
    }


def fill_missing_week_with_placeholder(channel_archive: dict, holidays: dict):
    """이번 주 식단표를 (5개 후보를 다 시도해도) 찾지 못한 채널에 대해,
    이번 주(월~금) 중 아직 아카이브에 없는 날짜를 '정보 없음' 상태의
    빈 데이터로 채워 넣는다.

    이렇게 해두지 않으면 프론트엔드가 오늘 날짜에 해당하는 데이터를 못 찾고
    엉뚱하게 예전(가장 오래된) 날짜를 기본값으로 보여줄 수 있다.
    """
    added = 0
    for d in rules.current_week_weekdays():
        date_iso = d.isoformat()
        if date_iso in channel_archive["days"]:
            continue  # 이미 과거 실행에서 채워진 날짜는 덮어쓰지 않음

        channel_archive["days"][date_iso] = empty_day_entry(d, holidays.get(date_iso))
        added += 1
    return added


def apply_public_holidays(archive: dict, holidays: dict) -> list:
    """평일 공휴일을 모든 채널에 '공휴일'로 표시한다. 새로 바뀐 '채널:날짜' 목록을 돌려준다.

    식당이 올린 내용과 무관하게 적용한다.
    - 식단표에 그 날짜가 아예 없으면(예: 12/31까지만 실린 식단표) 새로 채운다.
    - 메뉴가 올라와 있으면 메뉴는 기록으로 남기고 공휴일 표시만 켠다(화면은 공휴일 안내).
    화면의 주 이동(‹ ›)에 빈 주가 생기지 않도록, 데이터가 있는 주에만 적용한다.
    """
    def monday_of(d: date) -> date:
        return d - timedelta(days=d.weekday())

    weeks = {
        monday_of(date.fromisoformat(date_iso))
        for channel in archive.values()
        for date_iso in channel["days"]
    }
    changed = []
    for date_iso, holiday_name in sorted(holidays.items()):
        d = date.fromisoformat(date_iso)
        if d.weekday() >= 5 or monday_of(d) not in weeks:
            continue
        for name, channel in archive.items():
            day = channel["days"].get(date_iso)
            if day is None:
                channel["days"][date_iso] = empty_day_entry(d, holiday_name)
            elif not day.get("is_holiday"):
                day["is_holiday"] = True
                day["holiday_name"] = holiday_name
            else:
                continue
            changed.append(f"{name}:{date_iso}")
    return changed


def apply_special_periods(archive: dict, holidays: dict) -> dict:
    """rules.CHANNEL_SPECIAL_PERIODS에 지정된 날짜를 안내문 + 고정 메뉴로 덮어쓴다.

    OCR 결과나 '정보 없음' 자리표시보다 우선한다. 매 실행마다 같은 내용으로 다시 쓰므로
    여러 번 돌아도 결과가 같다(멱등). 공휴일과 겹치면 공휴일 표시는 그대로 유지한다.
    반환값: {채널명: 적용 일수}
    """
    applied = {}
    for name in rules.CHANNEL_SPECIAL_PERIODS:
        if name not in archive:
            continue
        for d in rules.special_period_dates(name):
            date_iso = d.isoformat()
            period = rules.special_period_for(name, date_iso)
            holiday_name = holidays.get(date_iso)
            archive[name]["days"][date_iso] = {
                "date": date_iso,
                "weekday_label": WEEKDAY_KR[d.weekday()],
                "is_holiday": holiday_name is not None,
                "holiday_name": holiday_name,
                "lunch_groups": rules.special_period_groups(period, "lunch_groups", date_iso),
                "dinner_groups": rules.special_period_groups(period, "dinner_groups", date_iso),
                "notice": period.get("notice"),
                "layout": period.get("layout"),
                "special": True,
            }
            applied[name] = applied.get(name, 0) + 1
    return applied


def main():
    menu_final_path = OUTPUT_DATA_DIR / "menu_final.json"
    if not menu_final_path.exists():
        print("menu_final.json이 없습니다. ocr_menu.py를 먼저 실행하세요.")
        return

    menu_outputs = json.loads(menu_final_path.read_text(encoding="utf-8"))

    now_kst = rules.now_kst()
    run_year = now_kst.year
    # 연말/연초 경계(12월에 스크래핑했는데 다음 해로 넘어가는 주간)를 대비해
    # 올해와 내년 공휴일을 함께 조회해둔다.
    holidays = holiday_utils.get_holidays([run_year, run_year + 1])

    archive = load_archive()

    for entry in menu_outputs:
        name = entry.get("name")
        label = rules.display_label(name, entry.get("label", name))

        if name not in archive:
            archive[name] = {"label": label, "post_url": entry.get("post_url"), "days": {}}
        else:
            archive[name]["label"] = label
            archive[name]["post_url"] = entry.get("post_url") or archive[name].get("post_url")

        if entry.get("status") == "skipped_already_complete":
            # ocr_menu.py가 "이번 주 데이터가 이미 있다"고 판단해 건너뛴 채널.
            # 기존 아카이브를 그대로 두면 되므로 아무것도 하지 않는다.
            print(f"[merge_archive] {name}: 이번 주 데이터가 이미 있어 그대로 둡니다.")
            continue

        if entry.get("status") != "success":
            # 최신 글을 일시적 오류로 못 읽은 경우, '원본 게시글 보기'가 지난주 글을
            # 가리키지 않도록 최신 글 주소로 갱신한다.
            if entry.get("latest_post_url"):
                archive[name]["post_url"] = entry["latest_post_url"]
            filled = fill_missing_week_with_placeholder(archive[name], holidays)
            print(
                f"[merge_archive] {name}: 이번 실행에서 식단표를 찾지 못했습니다"
                f"({entry.get('status')}, 사유: {entry.get('reason')}). "
                f"이번 주 {filled}일치를 '정보 없음'으로 채웠습니다."
            )
            continue

        menu = entry.get("menu", {})
        added = 0
        for day in menu.get("days", []):
            day_entry = build_day_entry(day, name, now_kst, holidays, bool(entry.get("rechecked")))
            if day_entry is None:
                continue
            archive[name]["days"][day_entry["date"]] = day_entry
            added += 1
        print(f"[merge_archive] {name}: {added}일치 병합 완료")

    for name, count in apply_special_periods(archive, holidays).items():
        print(f"[merge_archive] {name}: 임시 운영 기간 {count}일치 안내문/고정 메뉴 적용")

    holiday_changes = apply_public_holidays(archive, holidays)
    if holiday_changes:
        print(f"[merge_archive] 공휴일 표시 적용: {', '.join(holiday_changes)}")

    save_archive(archive)
    print(f"\n아카이브 저장 완료: {ARCHIVE_PATH}")
    for name, ch in archive.items():
        print(f"  - {name}: 누적 {len(ch['days'])}일치")


if __name__ == "__main__":
    main()
