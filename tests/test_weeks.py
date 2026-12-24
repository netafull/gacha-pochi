"""発売週の換算(weeks.py)のテスト。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import weeks  # noqa: E402


def wk(maker, ym, label):
    return weeks.parse_week(maker, ym, label)


class TestBandai(unittest.TestCase):
    def test_first_is_wednesday(self):
        # 2025年1月1日は水曜。日曜始まりの行: 12/29〜1/4 が第1週 → 月曜にそろえると 12/30
        self.assertEqual(wk("bandai", "2025-01", "1月第1週より順次")["week"], "2024-12-30")
        self.assertEqual(wk("bandai", "2025-01", "1月第2週より順次")["week"], "2025-01-06")
        self.assertEqual(wk("bandai", "2025-01", "1月第5週より順次")["week"], "2025-01-27")

    def test_first_is_sunday(self):
        # 2026年3月1日は日曜。第1週は 3/1〜3/7 の行 → 月曜始まりでは 3/2 の週(前月の週にはしない)
        self.assertEqual(wk("bandai", "2026-03", "3月第1週より順次")["week"], "2026-03-02")
        self.assertEqual(wk("bandai", "2026-03", "3月第4週より順次")["week"], "2026-03-23")

    def test_first_is_monday_and_tuesday(self):
        self.assertEqual(wk("bandai", "2026-06", "6月第1週より順次")["week"], "2026-06-01")  # 月曜
        self.assertEqual(wk("bandai", "2026-12", "12月第1週より順次")["week"], "2026-11-30")  # 火曜
        self.assertEqual(wk("bandai", "2026-12", "12月第4週より順次")["week"], "2026-12-21")

    def test_year_crossing_label(self):
        self.assertEqual(wk("bandai", "2026-12", "1月第2週より順次")["week"], "2027-01-04")

    def test_tbd_and_unknown(self):
        self.assertEqual(wk("bandai", "2027-01", "未定"), {"week": None, "tbd": True, "known": True, "shifted": False})
        r = wk("bandai", "2027-01", "近日発売")
        self.assertFalse(r["known"])
        self.assertIsNone(r["week"])
        self.assertFalse(wk("bandai", "2026-12", "12月第9週より順次")["known"])


class TestTta(unittest.TestCase):
    def test_monday_label(self):
        r = wk("tta", "2026-12", "12月21日週発売")
        self.assertEqual(r["week"], "2026-12-21")
        self.assertFalse(r["shifted"])

    def test_non_monday_is_shifted(self):
        r = wk("tta", "2026-12", "12月23日週発売")
        self.assertEqual(r["week"], "2026-12-21")
        self.assertTrue(r["shifted"])

    def test_year_crossing(self):
        self.assertEqual(wk("tta", "2027-01", "12月28日週発売")["week"], "2026-12-28")
        self.assertEqual(wk("tta", "2026-12", "1月4日週発売")["week"], "2027-01-04")

    def test_month_only_and_no_heading(self):
        self.assertEqual(wk("tta", "2027-01", "1月発売予定")["tbd"], True)
        r = wk("tta", "2020-01", None)
        self.assertEqual((r["week"], r["tbd"], r["known"]), (None, False, True))
        self.assertFalse(wk("tta", "2026-02", "2月30日週発売")["known"])


class TestLabels(unittest.TestCase):
    def test_range_and_title(self):
        self.assertEqual(weeks.week_range_label("2026-12-21"), "12月21日〜27日")
        self.assertEqual(weeks.week_range_label("2026-12-28"), "12月28日〜1月3日")
        self.assertEqual(weeks.week_title("2026-12-28"), "2026年12月28日の週")


if __name__ == "__main__":
    unittest.main()
