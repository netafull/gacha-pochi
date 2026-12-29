"""巡回(scripts/crawl.py)のテスト: 新規・発売週の変更・外れ・延期・詳細の取得と、歯止め(データを壊さず止める)。
ネットワークは使わない(FakeSource が合成HTMLを返す)。"""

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
import htmlfix as hf  # noqa: E402
from fetch import BlockedError, Getter  # noqa: E402

CFG = {"request_interval": 0, "max_requests": 90, "max_details": 80, "max_detail_fail": 3, "far_month_from_day": 20,
       "max_month_items": 400, "month_drop_min": 4, "month_drop_ratio": 0.5, "max_parse_fail_ratio": 0.3,
       "detail_fail_min": 3, "parse_fail_min_items": 5}
DAY = datetime.date(2026, 12, 10)  # 20日より前(翌々月は取らない)
JANS = ["4582770070729", "4582770070507", "4582770071030", "4582770081688", "4582770070743", "4582770070200"]


def bandai_month(ym="2026-12", weeks=None):
    weeks = weeks if weeks is not None else [(hf.bandai_nth(12, 1), [(JANS[0], "A", "300"), (JANS[1], "B", "400")]),
                                             (hf.bandai_nth(12, 3), [(JANS[2], "C", "500"), (JANS[3], "D", "300")])]
    return hf.bandai_list(ym, [hf.bandai_week(lbl, [hf.bandai_card(j, n, p, resale=(n.endswith("再")))
                                                   for j, n, p in cards]) for lbl, cards in weeks])


def tta_month(ym="2026-12", groups=None):
    groups = groups if groups is not None else [(hf.tta_label(12, 7), [("Y1", "ポケモン テスト"), ("Y2", "T2")]),
                                                (hf.tta_label(12, 21), [("Y3", "T3"), ("Y4", "T4")])]
    return hf.tta_list(ym, [hf.tta_group(lbl, items) for lbl, items in groups])


class FakeSource:
    """crawl.Source の代わり。lists[(maker, ym)] / details[(maker, key)] / notices を返し、呼ばれた順を記録する。"""

    def __init__(self, lists=None, details=None, notices=None, raise_on=None, budget=1000):
        self.lists, self.details, self.notices = lists or {}, details or {}, notices
        self.raise_on, self.budget, self.calls = raise_on or {}, budget, []

    def _hit(self, key):
        self.calls.append(key)
        if key in self.raise_on:
            raise self.raise_on[key]

    def list_html(self, maker, ym):
        self._hit(("list", maker, ym))
        return self.lists.get((maker, ym))

    def detail_html(self, maker, key):
        self._hit(("detail", maker, key))
        if key not in self.details:
            raise OSError("not found")
        return self.details[key]

    def notices_html(self):
        self._hit(("notices",))
        return self.notices

    def can_fetch(self):
        return len(self.calls) < self.budget


def default_details():
    d = {j + "000": hf.bandai_detail(f"B{j}") for j in JANS}
    d.update({f"Y{i}": hf.tta_detail(f"T{i}", price=f"{200 + i}円(税込)") for i in range(1, 10)})
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = crawl.Store(Path(self.tmp.name) / "data")

    def tearDown(self):
        self.tmp.cleanup()

    def run_with(self, lists, day=DAY, details=None, notices=None, cfg=None, **kw):
        src = FakeSource(lists, default_details() if details is None else details, notices, **kw)
        return crawl.run(src, self.store, day, cfg or CFG), src

    def item(self, iid):
        return self.store.load(iid)

    def snapshot(self):
        return {p.name: p.read_text(encoding="utf-8") for p in sorted(self.store.dir.glob("*.json"))}

    def base_lists(self, over=None):
        lists = {("bandai", "2026-12"): bandai_month(), ("tta", "2026-12"): tta_month()}
        lists.update(over or {})
        return lists


class TestNew(Base):
    def test_new_items_and_details(self):
        r, src = self.run_with(self.base_lists())
        self.assertEqual(len(r["new"]["bandai"]), 4)
        self.assertEqual(len(r["new"]["tta"]), 4)
        a = self.item(f"bandai-{JANS[0]}")
        self.assertEqual(a["price"], 300)
        self.assertEqual(a["jan"], JANS[0])
        self.assertEqual(a["link"], f"https://gashapon.jp/products/detail.php?jan_code={JANS[0]}000")
        self.assertEqual(a["schedule"][0]["label"], "12月第1週より順次")
        self.assertEqual(a["schedule"][0]["week"], "2026-11-30")
        self.assertEqual((a["types"], a["age"], a["detail_on"]), ("全6種", "15才以上", "2026-12-10"))
        self.assertFalse(a["initial"])
        t = self.item("tta-Y1")
        self.assertEqual((t["price"], t["types"], t["jan"]), (201, "全5種", "4904790913563"))
        self.assertEqual(t["schedule"][0]["week"], "2026-12-07")
        # 当月・翌月の一覧(2社)＋おしらせ＋詳細8件
        self.assertEqual(len([c for c in src.calls if c[0] == "list"]), 4)
        self.assertEqual(len([c for c in src.calls if c[0] == "detail"]), 8)

    def test_description_never_stored(self):
        self.run_with(self.base_lists())
        for text in self.snapshot().values():
            self.assertNotIn("DESCMARKER", text)
            self.assertNotIn("example.invalid", text)  # 画像URLも持たない

    def test_details_only_once(self):
        self.run_with(self.base_lists())
        _, src = self.run_with(self.base_lists(), day=DAY + datetime.timedelta(days=1))
        self.assertEqual([c for c in src.calls if c[0] == "detail"], [])

    def test_detail_limit_and_order(self):
        r, src = self.run_with(self.base_lists(), cfg=dict(CFG, max_details=2))
        got = [c[2] for c in src.calls if c[0] == "detail"]
        self.assertEqual(len(got), 2)
        self.assertEqual(r["details"], 2)
        # 発売の近い週から(バンダイ第1週=11/30 の2件)
        self.assertCountEqual(got, [JANS[0] + "000", JANS[1] + "000"])

    def test_far_month_after_20th(self):
        _, src = self.run_with(self.base_lists(), day=datetime.date(2026, 12, 24))
        self.assertIn(("list", "bandai", "2027-02"), src.calls)
        self.assertIn(("list", "tta", "2027-02"), src.calls)


class TestChanges(Base):
    def test_week_change_is_history(self):
        self.run_with(self.base_lists())
        moved = bandai_month(weeks=[(hf.bandai_nth(12, 1), [(JANS[1], "B", "400")]),
                                    (hf.bandai_nth(12, 3), [(JANS[0], "A", "300"), (JANS[2], "C", "500"), (JANS[3], "D", "300")])])
        r, _ = self.run_with(self.base_lists({("bandai", "2026-12"): moved}), day=DAY + datetime.timedelta(days=1))
        a = self.item(f"bandai-{JANS[0]}")
        self.assertEqual(a["schedule"][0]["week"], "2026-12-14")
        self.assertEqual(a["history"][-1]["changes"], ["発売週の変更（2026年12月）: 12月第1週より順次 → 12月第3週より順次"])
        self.assertIn(f"bandai-{JANS[0]}", r["changed"])

    def test_tbd_to_week(self):
        lists = self.base_lists({("bandai", "2027-01"): bandai_month("2027-01", [(hf.BANDAI_TBD, [(JANS[4], "E", "300")])])})
        self.run_with(lists)
        e = self.item(f"bandai-{JANS[4]}")["schedule"][0]
        self.assertTrue(e["tbd"])
        self.assertIsNone(e["week"])
        lists[("bandai", "2027-01")] = bandai_month("2027-01", [(hf.bandai_nth(1, 2), [(JANS[4], "E", "300")])])
        self.run_with(lists, day=DAY + datetime.timedelta(days=1))
        it = self.item(f"bandai-{JANS[4]}")
        self.assertEqual(it["schedule"][0]["week"], "2027-01-04")
        self.assertIn("未定 → 1月第2週より順次", it["history"][-1]["changes"][0])

    def test_gone_and_back(self):
        self.run_with(self.base_lists())
        less = tta_month(groups=[(hf.tta_label(12, 7), [("Y1", "ポケモン テスト"), ("Y2", "T2")]),
                                 (hf.tta_label(12, 21), [("Y3", "T3")])])
        r, _ = self.run_with(self.base_lists({("tta", "2026-12"): less}), day=DAY + datetime.timedelta(days=1))
        self.assertEqual(r["gone"], ["tta-Y4"])
        it = self.item("tta-Y4")
        self.assertEqual(it["schedule"][0]["gone_since"], "2026-12-11")
        self.assertIn("から外れた", it["history"][-1]["changes"][0])
        self.run_with(self.base_lists(), day=DAY + datetime.timedelta(days=2))
        it = self.item("tta-Y4")
        self.assertIsNone(it["schedule"][0]["gone_since"])
        self.assertIn("再び掲載", it["history"][-1]["changes"][0])

    def test_postponed_to_next_month(self):
        self.run_with(self.base_lists())
        less = tta_month(groups=[(hf.tta_label(12, 7), [("Y1", "ポケモン テスト"), ("Y2", "T2")]),
                                 (hf.tta_label(12, 21), [("Y3", "T3")])])
        nxt = tta_month("2027-01", [(hf.tta_label(1, 11), [("Y4", "T4")])])
        self.run_with(self.base_lists({("tta", "2026-12"): less, ("tta", "2027-01"): nxt}), day=DAY + datetime.timedelta(days=1))
        it = self.item("tta-Y4")
        self.assertEqual([e["ym"] for e in it["schedule"]], ["2026-12", "2027-01"])
        self.assertEqual(crawl.primary_entry(it)["week"], "2027-01-11")
        self.assertEqual(len(it["history"][-1]["changes"]), 2)  # 外れた＋掲載

    def test_resale_entry(self):
        self.run_with(self.base_lists())
        nxt = bandai_month("2027-01", [(hf.bandai_nth(1, 2), [(JANS[0], "A再", "300")])])
        self.run_with(self.base_lists({("bandai", "2027-01"): nxt}), day=DAY + datetime.timedelta(days=1))
        it = self.item(f"bandai-{JANS[0]}")
        self.assertEqual(len(it["schedule"]), 2)
        self.assertTrue(it["schedule"][1]["resale"])
        self.assertEqual(crawl.primary_entry(it)["ym"], "2026-12")  # 表示は最初の発売
        self.assertTrue(it["history"][-1]["changes"][0].startswith("再入荷として"))

    def test_price_change(self):
        self.run_with(self.base_lists())
        up = bandai_month(weeks=[(hf.bandai_nth(12, 1), [(JANS[0], "A", "400"), (JANS[1], "B", "400")]),
                                 (hf.bandai_nth(12, 3), [(JANS[2], "C", "500"), (JANS[3], "D", "300")])])
        self.run_with(self.base_lists({("bandai", "2026-12"): up}), day=DAY + datetime.timedelta(days=1))
        it = self.item(f"bandai-{JANS[0]}")
        self.assertEqual(it["price"], 400)
        self.assertIn("価格: 300円 → 400円", it["history"][-1]["changes"])

    def test_notice_attached(self):
        notices = hf.tta_notices([("ポケモン テスト", "/info/info2611_001.html"), ("該当なし", "/info/x.html")])
        r, _ = self.run_with(self.base_lists(), notices=notices)
        it = self.item("tta-Y1")
        self.assertEqual(it["notices"][0]["url"], "https://www.takaratomy-arts.co.jp/info/info2611_001.html")
        self.assertEqual(r["notices"], ["tta-Y1"])
        r, _ = self.run_with(self.base_lists(), notices=notices, day=DAY + datetime.timedelta(days=1))
        self.assertEqual(r["notices"], [])  # 2回目は付け直さない


class TestGuards(Base):
    def assert_aborts_without_writes(self, lists, **kw):
        self.run_with(self.base_lists())
        before = self.snapshot()
        with self.assertRaises(crawl.CrawlAbort):
            self.run_with(lists, day=DAY + datetime.timedelta(days=1), **kw)
        self.assertEqual(self.snapshot(), before)

    def test_current_month_zero(self):
        self.assert_aborts_without_writes(self.base_lists({("bandai", "2026-12"): bandai_month(weeks=[])}))

    def test_current_month_wrong_month(self):
        self.assert_aborts_without_writes(self.base_lists({("tta", "2026-12"): tta_month("2026-11")}))

    def test_current_month_unparsable(self):
        self.assert_aborts_without_writes(self.base_lists({("tta", "2026-12"): "<html>メンテナンス</html>"}))

    def test_sudden_drop(self):
        one = bandai_month(weeks=[(hf.bandai_nth(12, 1), [(JANS[0], "A", "300")])])
        self.assert_aborts_without_writes(self.base_lists({("bandai", "2026-12"): one}))

    def test_parse_fail_ratio(self):
        bad = bandai_month(weeks=[("謎の見出し", [(j, f"N{j}", "300") for j in JANS])])
        self.assert_aborts_without_writes(self.base_lists({("bandai", "2026-12"): bad}))

    def test_too_many(self):
        self.assert_aborts_without_writes(self.base_lists(), cfg=dict(CFG, max_month_items=3))

    def test_detail_fail_ratio(self):
        broken = {k: "<html>壊れた</html>" for k in default_details()}
        lists = self.base_lists()
        before = self.snapshot()
        with self.assertRaises(crawl.CrawlAbort):
            self.run_with(lists, details=broken)
        self.assertEqual(self.snapshot(), before)

    def test_blocked_stops_everything(self):
        self.run_with(self.base_lists())
        before = self.snapshot()
        with self.assertRaises(BlockedError):
            self.run_with(self.base_lists(), day=DAY + datetime.timedelta(days=1),
                          raise_on={("list", "tta", "2026-12"): BlockedError("HTTP 429", status=429)})
        self.assertEqual(self.snapshot(), before)

    def test_future_month_unpublished_is_skipped(self):
        lists = self.base_lists({("bandai", "2027-01"): bandai_month("2026-12"), ("tta", "2027-01"): tta_month("2027-01", [])})
        r, _ = self.run_with(lists)
        self.assertEqual(sorted(r["months"]), ["bandai:2026-12:4", "tta:2026-12:4"])

    def test_future_month_emptied_aborts(self):
        # 記録済みが month_drop_min 件以上あるのに0件: 読み取りの崩れを疑って止める
        nxt = bandai_month("2027-01", [(hf.BANDAI_TBD, [(JANS[4], "E", "300")])])
        self.run_with(self.base_lists({("bandai", "2027-01"): nxt}))
        before = self.snapshot()
        with mock.patch.dict(CFG, {"month_drop_min": 1}), self.assertRaises(crawl.CrawlAbort):
            self.run_with(self.base_lists({("bandai", "2027-01"): bandai_month("2027-01", [])}), day=DAY + datetime.timedelta(days=1))
        self.assertEqual(self.snapshot(), before)

    def test_future_month_few_items_emptied_marks_gone(self):
        # 先出しの数件が取り下げられて0件になっただけなら止めない(2026-12-29 タカラトミーアーツの2027年2月)
        nxt = tta_month("2027-01", [("", [("Y9", "先出しの品")])])
        self.run_with(self.base_lists({("tta", "2027-01"): nxt}), details={**default_details(), "Y9": default_details()["Y2"]})
        empty = self.base_lists({("tta", "2027-01"): tta_month("2027-01", [])})
        day = DAY + datetime.timedelta(days=1)
        r, _ = self.run_with(empty, day=day)
        self.assertEqual(r["gone"], ["tta-Y9"])
        r, _ = self.run_with(empty, day=day + datetime.timedelta(days=1))
        self.assertEqual(r["gone"], [])

    def test_single_detail_failure_does_not_stop(self):
        details = default_details()
        del details["Y2"]
        r, _ = self.run_with(self.base_lists(), details=details)
        self.assertEqual(r["detail_failed"], ["tta-Y2"])
        self.assertEqual(self.item("tta-Y2")["detail_fail"], 1)
        self.assertIsNone(self.item("tta-Y2")["detail_on"])

    def test_detail_gives_up_after_max_fail(self):
        details = default_details()
        del details["Y2"]
        for i in range(3):
            self.run_with(self.base_lists(), details=details, day=DAY + datetime.timedelta(days=i))
        _, src = self.run_with(self.base_lists(), details=details, day=DAY + datetime.timedelta(days=3))
        self.assertNotIn(("detail", "tta", "Y2"), src.calls)


class TestMain(Base):
    def test_main_blocked_returns_1(self):
        def blocked(url, user_agent=None):
            raise BlockedError("HTTP 403", status=403)
        with mock.patch("fetch.fetch_text", blocked), mock.patch.object(Getter, "__init__", lambda self, *a, **k: (
                setattr(self, "interval", 0), setattr(self, "max_requests", 5), setattr(self, "user_agent", "x"),
                setattr(self, "fetcher", blocked), setattr(self, "count", 0), setattr(self, "_last", 0.0),
                setattr(self, "log", [])) and None):
            rc = crawl.main(["--data-dir", str(self.store.dir.parent), "--today", "2026-12-10", "--summary-file", ""])
        self.assertEqual(rc, 1)
        self.assertEqual(self.snapshot(), {})

    def test_import_raw(self):
        raw = Path(self.tmp.name) / "raw"
        (raw / "lists").mkdir(parents=True)
        (raw / "details").mkdir()
        (raw / "lists" / "bandai-2025-01.html").write_text(
            bandai_month("2025-01", [(hf.bandai_nth(1, 5), [(JANS[0], "A", "300")])]), encoding="utf-8")
        (raw / "lists" / "bandai-2026-12.html").write_text(bandai_month(), encoding="utf-8")
        (raw / "lists" / "tta-2026-12.html").write_text(tta_month(), encoding="utf-8")
        (raw / "details" / f"bandai-{JANS[1]}000.html").write_text(hf.bandai_detail("B"), encoding="utf-8")
        (raw / "lists" / "tta-2025-06.html").write_text(
            tta_month("2025-06", [(None, [("Y8", "週の無い古い月")])]), encoding="utf-8")
        rc = crawl.main(["--data-dir", str(self.store.dir.parent), "--today", "2026-12-24", "--import-raw", str(raw),
                         "--since", "tta:2025-07"])
        self.assertEqual(rc, 0)
        a = self.item(f"bandai-{JANS[0]}")
        self.assertTrue(a["initial"])
        self.assertEqual([e["ym"] for e in a["schedule"]], ["2025-01", "2026-12"])
        self.assertEqual(a["history"], [])  # 初期取り込みでは履歴を作らない
        self.assertEqual(self.item(f"bandai-{JANS[1]}")["types"], "全6種")
        self.assertIsNone(self.item("tta-Y1")["price"])  # 詳細が無ければ価格未取得のまま
        self.assertFalse((self.store.dir.parent / "run_summary.json").exists())
        self.assertIsNone(self.item("tta-Y8"))  # --since より前の月は取り込まない


class TestHelpers(unittest.TestCase):
    def test_months_for(self):
        self.assertEqual(crawl.months_for(datetime.date(2026, 12, 10), CFG), ["2026-12", "2027-01"])
        self.assertEqual(crawl.months_for(datetime.date(2026, 12, 20), CFG), ["2026-12", "2027-01", "2027-02"])

    def test_store_rejects_bad_id(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                crawl.Store(Path(d)).path("../x")

    def test_store_broken_json(self):
        with tempfile.TemporaryDirectory() as d:
            s = crawl.Store(Path(d))
            s.dir.mkdir(parents=True)
            (s.dir / "tta-Y1.json").write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                s.load_all()

    def test_summary_json_shape(self):
        r = crawl.empty_result()
        r["new"] = {"bandai": ["bandai-1"]}
        s = crawl.summarize(r, 5)
        self.assertEqual(s["new"], {"バンダイ": 1})
        json.dumps(s)


if __name__ == "__main__":
    unittest.main()
