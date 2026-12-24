"""サイト生成(scripts/generate_site.py)のテスト。一時フォルダにデータを作って生成する。"""

from __future__ import annotations

import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import crawl  # noqa: E402
import generate_site as gs  # noqa: E402
import htmlfix as hf  # noqa: E402
from test_crawl import CFG, JANS, FakeSource, default_details  # noqa: E402

TODAY = datetime.date(2026, 12, 24)  # 木曜。今週=12/21、来週=12/28
NOW = datetime.datetime(2026, 12, 24, 7, 50, tzinfo=gs.JST)


def lists():
    return {
        ("bandai", "2026-12"): hf.bandai_list("2026-12", [
            hf.bandai_week(hf.bandai_nth(12, 1), [hf.bandai_card(JANS[0], "バンダイ先週以前", "300")]),
            hf.bandai_week(hf.bandai_nth(12, 4), [hf.bandai_card(JANS[1], "バンダイ今週", "400"),
                                                 hf.bandai_card(JANS[2], "バンダイ今週プレミアム", "1,500", ("premium", "プレミアム"))]),
        ]),
        ("bandai", "2027-01"): hf.bandai_list("2027-01", [hf.bandai_week(hf.BANDAI_TBD, [hf.bandai_card(JANS[3], "バンダイ未定", "500")])]),
        ("tta", "2026-12"): hf.tta_list("2026-12", [
            hf.tta_group(hf.tta_label(12, 21), [("Y1", "ポケモン 今週")]),
            hf.tta_group(hf.tta_label(12, 28), [("Y2", "来週のタカラトミーアーツ")]),
        ]),
    }


class GenBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.data, self.docs = base / "data", base / "docs"
        store = crawl.Store(self.data)
        # 初期取り込み(過去分): 2025年1月のバンダイ1件(詳細なし)と、タカラトミーアーツの古い形式1件
        raw = {("bandai", "2025-01"): hf.bandai_list("2025-01", [hf.bandai_week(hf.bandai_nth(1, 5), [
            hf.bandai_card(JANS[4], "過去のバンダイ", "300")])]),
               ("tta", "2025-01"): hf.tta_list("2025-01", [hf.tta_group(None, [("Y9", "過去のタカラトミーアーツ")])])}
        crawl.run(FakeSource(raw, {}, None), store, TODAY, CFG, months=["2025-01"], initial=True, track_gone=False)
        # 日次巡回(新着): 2日前に見つけた扱い
        crawl.run(FakeSource(lists(), default_details(), None), store, TODAY - datetime.timedelta(days=2), CFG,
                  months=["2026-12", "2027-01"])
        self.items = crawl.load_all(self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, **cfg):
        with mock.patch.dict(gs.CONFIG, cfg):
            return gs.generate(self.data, self.docs, TODAY, NOW)

    def read(self, rel):
        return (self.docs / rel).read_text(encoding="utf-8")


class TestPages(GenBase):
    def test_all_pages_exist(self):
        r = self.build()
        self.assertEqual(r["items"], 8)
        for rel in ["index.html", "week/index.html", "week/2026-12-21/index.html", "week/2026-12-28/index.html",
                    "archive/index.html", "archive/2026-12/index.html", "archive/2025-01/index.html",
                    "maker/index.html", "maker/bandai/index.html", "maker/tta/2026-12/index.html",
                    "price/index.html", "price/300/index.html", "price/600/index.html",
                    f"items/bandai-{JANS[1]}/index.html", "items/tta-Y1/index.html", "search/index.html", "about/index.html",
                    "search-index.json", "sitemap.xml", "robots.txt", "feed.json", "CNAME", ".nojekyll",
                    "icons/capsule/300.svg", "icons/capsule/none.svg"]:
            self.assertTrue((self.docs / rel).exists(), rel)
        self.assertEqual(self.read("CNAME"), "gacha.netaful.jp\n")

    def test_top_this_and_next_week(self):
        self.build()
        top = self.read("index.html")
        this_i, next_i = top.index("今週発売"), top.index("来週発売")
        self.assertTrue(this_i < top.index("バンダイ今週") < next_i)
        self.assertTrue(this_i < top.index("ポケモン 今週") < next_i)
        self.assertGreater(top.index("来週のタカラトミーアーツ"), next_i)
        self.assertIn("発売週がまだ決まっていないもの（1件）", top)
        self.assertIn("バンダイ未定", top)
        # 新着: 初期取り込み分は出さない
        new_part = top[top.index("新着（"):]
        self.assertNotIn("過去のバンダイ", new_part)

    def test_week_page_has_both_makers_and_official_labels(self):
        self.build()
        page = self.read("week/2026-12-21/index.html")
        self.assertIn("12月第4週より順次", page)
        self.assertIn("12月21日週発売", page)
        self.assertIn("バンダイ 2件・タカラトミーアーツ 1件", page)
        self.assertIn('href="/week/2026-12-28/"', page)
        # スマホ幅で横スクロールにならないよう、表ではなくトップと同じカードで出す(価格・種類数がカードに入る)
        self.assertNotIn('<table class="list"', page)
        self.assertIn('class="item"', page)
        self.assertIn('<div class="price">400円・全6種</div>', page)

    def test_item_page_facts_only(self):
        self.build()
        page = self.read(f"items/bandai-{JANS[1]}/index.html")
        for s in ("400円", "全6種", "15才以上", JANS[1], "12月第4週より順次（12月21日〜27日の週）", "gashapon.jp/products/detail.php"):
            self.assertIn(s, page)
        tta = self.read("items/tta-Y1/index.html")
        self.assertIn("品番", tta)
        self.assertIn("4904790913563", tta)
        for p in self.docs.rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("DESCMARKER", text, p)
            self.assertNotIn("example.invalid", text, p)

    def test_unknown_price_not_in_bands(self):
        self.build()
        idx = self.read("price/index.html")
        self.assertIn("価格をまだ取得していないシリーズ（1件", idx)  # Y9(詳細なし)
        self.assertIn("1,500円", self.read("price/600/index.html"))
        self.assertIn("価格未取得", self.read("items/tta-Y9/index.html"))

    def test_old_format_month_page(self):
        self.build()
        self.assertIn("週の記載なし（古い形式の月）", self.read("archive/2025-01/index.html"))


class TestFeedAndMeta(GenBase):
    def test_feed(self):
        self.build()
        feed = json.loads(self.read("feed.json"))
        self.assertEqual((feed["version"], feed["site"], feed["site_url"]), (1, "gacha", "https://gacha.netaful.jp/"))
        ids = [i["id"] for i in feed["items"]]
        self.assertIn("gacha:tta-Y1", ids)
        self.assertNotIn(f"gacha:bandai-{JANS[4]}", ids)  # 初期取り込み分は入れない
        it = next(i for i in feed["items"] if i["id"] == "gacha:tta-Y1")
        self.assertEqual(it["date"], "2026-12-22")
        self.assertEqual(it["brand"], "タカラトミーアーツ")
        self.assertTrue(it["icon"].startswith("https://gacha.netaful.jp/icons/capsule/"))
        self.assertNotIn("image", it)

    def test_feed_window(self):
        with mock.patch.dict(gs.CONFIG, {"feed_days": 1}):
            gs.generate(self.data, self.docs, TODAY, NOW)
        self.assertEqual(json.loads(self.read("feed.json"))["items"], [])

    def test_disclosure_and_tags_follow_config(self):
        self.build(ga_measurement_id="", adsense_client_id="", adsense_ad_slot="")
        top = self.read("index.html")
        self.assertNotIn("googletagmanager", top)
        self.assertNotIn("adsbygoogle", top)
        self.assertNotIn("Googleアナリティクス", top)
        self.build(ga_measurement_id="G-TEST", adsense_client_id="", adsense_ad_slot="")
        top = self.read("index.html")
        self.assertIn("gtag/js?id=G-TEST", top)
        self.assertIn("Googleアナリティクス（Cookie）を利用しています。", top)
        self.build(ga_measurement_id="G-TEST", adsense_client_id="ca-pub-1", adsense_ad_slot="123")
        top = self.read("index.html")
        self.assertIn("当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。", top)
        self.assertIn('data-ad-slot="123"', top)

    def test_non_official_and_about(self):
        self.build()
        self.assertIn("株式会社バンダイ・株式会社タカラトミーアーツとは関係のない非公式サイトです", self.read("index.html"))
        about = self.read("about/index.html")
        self.assertIn("日曜始まりのカレンダーの行", about)
        self.assertIn("出荷予定日の3日目以降の週で表記", about)

    def test_sitemap_robots_search(self):
        self.build()
        sm = self.read("sitemap.xml")
        self.assertIn("<loc>https://gacha.netaful.jp/week/2026-12-21/</loc>", sm)
        self.assertIn(f"<loc>https://gacha.netaful.jp/items/bandai-{JANS[1]}/</loc>", sm)
        self.assertIn("User-agent: GPTBot\n", self.read("robots.txt"))
        idx = json.loads(self.read("search-index.json"))
        hit = next(x for x in idx if x["i"] == "tta-Y1")
        self.assertIn("Y1", hit["c"])
        self.assertEqual(hit["m"], "tta")

    def test_stale_pages_removed(self):
        self.build()
        (self.docs / "items" / "bandai-0000000000000").mkdir(parents=True)
        (self.docs / "week" / "2020-01-06").mkdir(parents=True)
        r = self.build()
        self.assertEqual(r["stale_removed"], 2)

    def test_html_escaped(self):
        store = crawl.Store(self.data)
        it = store.load("tta-Y1")
        it["name"] = '<script>alert(1)</script>'
        store.save(it)
        self.build()
        self.assertNotIn("<script>alert(1)</script>", self.read("items/tta-Y1/index.html"))


if __name__ == "__main__":
    unittest.main()
