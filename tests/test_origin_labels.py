"""메뉴 칸에 섞여 읽힌 원산지 표기 제거 테스트.

실행: python -m unittest discover -s tests
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import rules  # noqa: E402


def clean(items, channel="gbsa", group="플러스바"):
    return rules.normalize_groups(channel, group, items)[0][1]


class OriginLabelTest(unittest.TestCase):
    def test_labels_seen_on_2026_12_28_week_are_removed(self):
        labels = ["소고기: 호주산", "고등어: 국내산", "돈육:국내산", "돈육: 국내산", "쭈꾸미: 베트남", "소고기:호주산"]
        self.assertEqual(clean(["매실차"] + labels), ["매실차"])

    def test_other_label_shapes_are_removed(self):
        labels = ["닭고기:브라질산", "※ 돈육: 국내산/미국산", "소고기: 호주산, 돈육: 국내산", "(배추: 중국산)"]
        self.assertEqual(clean(labels, "nano_gaeram", "A코너"), [])

    def test_dishes_are_kept(self):
        dishes = ["베트남쌀국수", "스페인오징어빠에야", "고기산적야채조림", "중국식볶음밥", "돈육김치찜(국내산)",
                  "100%현미밥 & 비빔고추장 & 참기름", "소스: 간장"]
        self.assertEqual(clean(dishes, "nano_gaeram", "A코너"), dishes)

    def test_archive_has_no_origin_labels(self):
        archive = json.loads((ROOT / "data" / "archive.json").read_text(encoding="utf-8"))
        left = [
            (name, date_iso, item)
            for name, channel in archive.items()
            for date_iso, day in channel["days"].items()
            for g in day["lunch_groups"] + day["dinner_groups"]
            for item in g["items"] if ":" in item or ":" in item
        ]
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
