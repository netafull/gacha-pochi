"""パーサー(bandai_parse・tta_parse・htmltext)のテスト。合成HTMLを使い、ネットワークは使わない。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import bandai_parse as bp  # noqa: E402
import htmlfix as hf  # noqa: E402
import tta_parse as tp  # noqa: E402
from htmltext import jan_ok, types_of, yen  # noqa: E402

JAN_A = "4582770070729"  # チェックデジットが合う
JAN_B = "4582770070507"


class TestBandaiList(unittest.TestCase):
    def setUp(self):
        self.html = hf.bandai_list("2026-12", [
            hf.bandai_week(hf.bandai_nth(12, 1), [hf.bandai_card(JAN_A, "テストA &amp; B", "300"),
                                                 hf.bandai_card(JAN_B, "テストB", "1,000", ("premium", "プレミアム"))]),
            hf.bandai_week(hf.bandai_nth(12, 3), [hf.bandai_card("4582770071030", "テストC", "400", resale=True)]),
            hf.bandai_week(hf.BANDAI_TBD, [hf.bandai_card("4582770081688", "テストD", "500")]),
        ])

    def test_groups_and_cards(self):
        r = bp.parse_list(self.html)
        self.assertEqual(r["ym"], "2026-12")
        self.assertEqual([g["label"] for g in r["groups"]], ["12月第1週より順次", "12月第3週より順次", "未定"])
        self.assertEqual(r["cards"], 4)  # ナビの c-card__link は数えない
        a, b = r["groups"][0]["items"]
        self.assertEqual(a["code"], JAN_A)
        self.assertEqual(a["jan_code"], JAN_A + "000")
        self.assertEqual(a["name"], "テストA & B")
        self.assertEqual(a["price"], 300)
        self.assertTrue(a["jan_valid"])
        self.assertEqual(b["price"], 1000)
        self.assertEqual((b["category_key"], b["category"]), ("premium", "プレミアム"))
        self.assertTrue(r["groups"][1]["items"][0]["resale"])
        self.assertFalse(a["resale"])

    def test_page_month_required(self):
        with self.assertRaises(bp.ParseError):
            bp.parse_list("<html><body>メンテナンス中</body></html>")

    def test_code_of(self):
        self.assertEqual(bp.code_of("4582770070729000"), "4582770070729")
        self.assertEqual(bp.code_of("12345"), "12345")


class TestBandaiDetail(unittest.TestCase):
    def test_facts_only(self):
        r = bp.parse_detail(hf.bandai_detail("名前", types="全5種＋シークレット1種"))
        self.assertEqual(r["release_text"], "2026年12月 第1週")
        self.assertEqual(r["price"], 300)
        self.assertEqual(r["types"], "全5種+シークレット1種")
        self.assertEqual(r["types_count"], 5)
        self.assertEqual(r["age"], "15才以上")
        self.assertEqual(r["name"], "名前")
        self.assertNotIn("DESCMARKER", repr(r))

    def test_no_definition(self):
        with self.assertRaises(bp.ParseError):
            bp.parse_detail("<html><body>404</body></html>")


class TestTtaList(unittest.TestCase):
    def test_weekly(self):
        html = hf.tta_list("2026-12", [hf.tta_group(hf.tta_label(12, 7), [("Y096457", "テスト1"), ("Y099687", "テスト  2")]),
                                       hf.tta_group(hf.tta_label(12, 21), [("Y913563", "テスト3")])])
        r = tp.parse_list(html)
        self.assertEqual(r["ym"], "2026-12")
        self.assertEqual([g["label"] for g in r["groups"]], ["12月7日週発売", "12月21日週発売"])
        self.assertEqual(r["groups"][0]["items"][1], {"code": "Y099687", "name": "テスト 2"})
        self.assertEqual(r["cards"], 3)  # 一覧の後ろの別枠(おすすめ等)は拾わない

    def test_old_format_and_month_only(self):
        r = tp.parse_list(hf.tta_list("2020-01", [hf.tta_group(None, [("Y871306", "古い")])]))
        self.assertEqual(r["groups"][0]["label"], None)
        r = tp.parse_list(hf.tta_list("2027-01", [hf.tta_group("<em>1</em>月発売予定", [("Y1", "先出し")])]))
        self.assertEqual(r["groups"][0]["label"], "1月発売予定")

    def test_page_month_required(self):
        with self.assertRaises(tp.ParseError):
            tp.parse_list("<html></html>")


class TestTtaDetail(unittest.TestCase):
    def test_facts_only(self):
        r = tp.parse_detail(hf.tta_detail("サンリオ<br />マスコット"))
        self.assertEqual(r["name"], "サンリオ マスコット")
        self.assertEqual(r["price"], 300)
        self.assertEqual(r["release_text"], "2026年12月（12月21日週発売）")
        self.assertEqual((r["types"], r["types_count"]), ("全5種", 5))
        self.assertEqual(r["jan"], "4904790913563")
        self.assertNotIn("DESCMARKER", repr(r))

    def test_bad_jan_and_price_without_tax(self):
        r = tp.parse_detail(hf.tta_detail("x", price="300円", jan="4904790913564"))
        self.assertIsNone(r["jan"])
        self.assertIsNone(r["price"])  # 「税込」の無い価格は採らない
        self.assertEqual(r["price_text"], "300円")

    def test_no_section(self):
        with self.assertRaises(tp.ParseError):
            tp.parse_detail("<html></html>")


class TestNotices(unittest.TestCase):
    def test_live_only(self):
        html = hf.tta_notices([("ポケモン テスト", "/info/info2611_001.html")], commented=[("古い告知", "/info/old.html")])
        r = tp.parse_notices(html)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["names"], ["ポケモン テスト"])
        self.assertEqual(r[0]["url"], "https://www.takaratomy-arts.co.jp/info/info2611_001.html")

    def test_no_news(self):
        self.assertEqual(tp.parse_notices("<html></html>"), [])


class TestHelpers(unittest.TestCase):
    def test_types(self):
        self.assertEqual(types_of("全6種"), ("全6種", 6))
        self.assertEqual(types_of("ラインナップは「A」の全 12 種類。"), ("全12種類", 12))
        self.assertEqual(types_of("全５種"), ("全5種", 5))
        self.assertEqual(types_of("種類はいろいろ"), (None, None))

    def test_yen_and_jan(self):
        self.assertEqual(yen("1,500"), 1500)
        self.assertEqual(yen("３００円"), 300)
        self.assertIsNone(yen("未定"))
        self.assertTrue(jan_ok(JAN_A))
        self.assertFalse(jan_ok("4582770070728"))
        self.assertFalse(jan_ok("123"))


if __name__ == "__main__":
    unittest.main()
