"""연말연시 날짜 확정 + 공휴일 강제 표시 회귀 테스트.

실행: python -m unittest discover -s tests
"""

import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import check_week_complete  # noqa: E402
import merge_archive  # noqa: E402
import rules  # noqa: E402

HOLIDAYS = {"2026-12-25": "기독탄신일", "2027-01-01": "1월1일", "2027-02-06": "설날", "2027-02-08": "설날"}


def kst(y, m, d):
    return datetime(y, m, d, 12, tzinfo=rules.KST)


def menu_day(iso):
    return {
        "date": iso, "weekday_label": "", "is_holiday": False, "holiday_name": None,
        "lunch_groups": [{"group_name": "A코너", "items": ["제육볶음"]}], "dinner_groups": [],
    }


class ResolveDateTest(unittest.TestCase):
    def test_january_in_last_week_of_december_is_next_year(self):
        # 2026-12-28 주간 식단표의 '01월 01일'이 2026-01-01로 저장되던 문제
        self.assertEqual(rules.resolve_date(1, 1, kst(2026, 12, 28)), date(2027, 1, 1))

    def test_december_in_first_week_of_january_is_last_year(self):
        self.assertEqual(rules.resolve_date(12, 31, kst(2027, 1, 1)), date(2026, 12, 31))

    def test_ordinary_week_keeps_current_year(self):
        self.assertEqual(rules.resolve_date(7, 6, kst(2026, 7, 8)), date(2026, 7, 6))

    def test_nonexistent_date_is_rejected(self):
        self.assertIsNone(rules.resolve_date(2, 30, kst(2027, 3, 1)))
        self.assertIsNone(rules.resolve_date(2, 29, kst(2027, 3, 1)))  # 2027년은 윤년이 아님

    def test_merged_day_uses_resolved_year(self):
        day = {"day_label": "금요일 01월 01일", "menu_groups": []}
        entry = merge_archive.build_day_entry(day, "rdb_center", kst(2026, 12, 28), HOLIDAYS)
        self.assertEqual(entry["date"], "2027-01-01")
        self.assertEqual(entry["weekday_label"], "금요일")
        self.assertTrue(entry["is_holiday"])


class PublicHolidayTest(unittest.TestCase):
    def setUp(self):
        self.archive = {
            # 식단표에 12/31까지만 실린 채널 (경과원)
            "gbsa": {"days": {"2026-12-31": menu_day("2026-12-31")}},
            # 공휴일에도 메뉴를 올린 채널
            "rdb_center": {"days": {"2027-01-01": menu_day("2027-01-01")}},
            # 그 주 데이터가 하나도 없는 채널
            "nano_gaeram": {"days": {}},
        }
        merge_archive.apply_public_holidays(self.archive, HOLIDAYS)

    def test_every_channel_shows_the_holiday(self):
        for name, channel in self.archive.items():
            day = channel["days"].get("2027-01-01")
            self.assertIsNotNone(day, name)
            self.assertTrue(day["is_holiday"], name)
            self.assertEqual(day["holiday_name"], "1월1일", name)

    def test_posted_menu_is_kept_in_archive(self):
        self.assertTrue(self.archive["rdb_center"]["days"]["2027-01-01"]["lunch_groups"])

    def test_working_days_are_untouched(self):
        self.assertEqual(self.archive["gbsa"]["days"]["2026-12-31"], menu_day("2026-12-31"))

    def test_weekends_and_weeks_without_data_are_not_added(self):
        for channel in self.archive.values():
            for iso in ("2026-12-25", "2027-02-06", "2027-02-08"):
                self.assertNotIn(iso, channel["days"])

    def test_holiday_counts_as_complete_so_retry_stops(self):
        for name in self.archive:
            self.assertTrue(check_week_complete.channel_has_real_data(self.archive, name, "2027-01-01"))


if __name__ == "__main__":
    unittest.main()
