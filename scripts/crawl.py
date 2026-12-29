#!/usr/bin/env python3
"""ガチャポチの日次巡回と、データ(data/items/<ID>.json)の更新。

対象はバンダイ(ガシャポン)とタカラトミーアーツ(ガチャ)の2社の公式の発売スケジュールだけ。
ID はバンダイが JAN(13桁)で `bandai-<JAN>`、タカラトミーアーツが品番で `tta-<品番>`。

日次の巡回(既定):
  1. 2社の一覧を、当月・翌月(日付が config の far_month_from_day 以降なら翌々月も)取る。2社×2〜3=4〜6リクエスト。
  2. タカラトミーアーツのガチャトップの「おしらせ」から延期のお知らせを拾う(1リクエスト)。
  3. 一覧に載っていて詳細をまだ取っていない商品だけ、詳細を取る(1回の上限 max_details)。
  リクエストの間隔は request_interval 秒(6秒以上)。401・403・429・チャレンジ画面は即停止して失敗にする。

一覧の変化の記録(商品ごとの schedule と history):
  - 同じ月の中で見出し(発売週)が変わったら「発売週: 旧 → 新」を履歴に残す(「未定」→ 週つき も同じ)。
  - その日に取った月の一覧から消えたら、その月の掲載に gone_since を付け「公式スケジュールから外れた」を残す。
    別の月に載り直したら、その月の掲載が増える(延期は「外れた」＋「掲載」の2行として残る)。
  - バンダイの「再入荷」の印は、その月の掲載に resale として持つ。
  - タカラトミーアーツの延期のお知らせは、題名の「」内と商品名が一致したら notices に付ける。

歯止め(どれかに当たったらデータを1件も書き換えずに失敗(終了コード1)で止める):
  - 一覧のページの年月が読めない・当月が別の月になっている・当月が0件
  - ある月の件数が、記録済み(外れていない)件数の month_drop_ratio 未満に急減(記録済みが month_drop_min 件以上のとき)
  - 1か月の件数が max_month_items を超える(構造変化で別枠の商品を拾った疑い)
  - 見出しが読めない商品・名前が空の商品・(バンダイの)価格が読めない商品の割合が max_parse_fail_ratio を超える
    (その月が parse_fail_min_items 件以上のとき)
  - 詳細を detail_fail_min 件以上取って、読めなかった割合が max_parse_fail_ratio を超える

ほかのモード:
  --import-raw DIR   backfill.py が保存した生HTMLを取り込む(初期データ作成用。ネットワークは使わない)
                     --since tta:2025-07 のように、メーカーごとの最初の月を指定できる
  --offline DIR      DIR の生HTML(backfill.py と同じ並び)を、取得結果の代わりに使う(テスト・手元確認用)
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import bandai_parse  # noqa: E402
import tta_parse  # noqa: E402
import weeks  # noqa: E402
from fetch import BlockedError, Getter  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

JST = datetime.timezone(datetime.timedelta(hours=9))
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
MAKERS = ("bandai", "tta")
PARSERS = {"bandai": bandai_parse, "tta": tta_parse}
MAKER_NAME = {"bandai": "バンダイ", "tta": "タカラトミーアーツ"}


class CrawlAbort(Exception):
    """歯止めに当たった。データは書き換えない。"""


# ---------------------------------------------------------------------------
# 保存
# ---------------------------------------------------------------------------

class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "items"

    def path(self, item_id: str) -> Path:
        if not re.fullmatch(r"(bandai|tta)-[A-Za-z0-9_-]+", item_id):
            raise ValueError(f"IDの形が違います: {item_id}")
        return self.dir / f"{item_id}.json"

    def load(self, item_id: str) -> dict | None:
        p = self.path(item_id)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            # 壊れたJSONを黙って空にしない
            raise ValueError(f"データJSONが読めません: {p} ({e})") from e

    def ids(self) -> list[str]:
        return sorted(p.stem for p in self.dir.glob("*.json")) if self.dir.is_dir() else []

    def load_all(self) -> dict[str, dict]:
        return {i: self.load(i) for i in self.ids()}

    def save(self, item: dict) -> None:
        atomic_write_text(self.path(item["id"]), json.dumps(item, ensure_ascii=False, indent=1) + "\n")


def load_all(data_dir: Path) -> list[dict]:
    return list(Store(data_dir).load_all().values())


# ---------------------------------------------------------------------------
# 小物
# ---------------------------------------------------------------------------

def ym_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{int(y)}年{int(m)}月"


def add_months(ym: str, n: int) -> str:
    y, m = map(int, ym.split("-"))
    m += n
    while m > 12:
        y, m = y + 1, m - 12
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}"


def months_for(today: datetime.date, cfg: dict) -> list[str]:
    cur = today.strftime("%Y-%m")
    out = [cur, add_months(cur, 1)]
    far = int(cfg.get("far_month_from_day", 20))
    if far and today.day >= far:
        out.append(add_months(cur, 2))
    return out


def norm_name(s: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s or "")).lower()


def item_id(maker: str, code: str) -> str:
    return f"{maker}-{code}"


def label_text(entry: dict) -> str:
    return entry.get("label") or "週の記載なし"


def primary_entry(item: dict) -> dict | None:
    """表示に使う「発売時期」: 外れていない・再入荷でない掲載のうち最も早い月 → 外れていない掲載 → 最後の掲載。"""
    sched = item.get("schedule") or []
    live = [e for e in sched if not e.get("gone_since")]
    first = [e for e in live if not e.get("resale")]
    for pool in (first, live):
        if pool:
            return sorted(pool, key=lambda e: e["ym"])[0]
    return sorted(sched, key=lambda e: e["ym"])[-1] if sched else None


def note_history(item: dict, today: str, change: str) -> None:
    hist = item.setdefault("history", [])
    if hist and hist[-1]["date"] == today:
        if change not in hist[-1]["changes"]:
            hist[-1]["changes"].append(change)
    else:
        hist.append({"date": today, "changes": [change]})


# ---------------------------------------------------------------------------
# 一覧1か月分の反映(メモリ上)
# ---------------------------------------------------------------------------

def new_item(maker: str, card: dict, today: str, initial: bool) -> dict:
    code = card["code"]
    is_bandai = maker == "bandai"
    return {
        "id": item_id(maker, code),
        "maker": maker,
        "code": code,
        "jan": code if is_bandai and card.get("jan_valid") else None,
        "name": card["name"],
        "link": bandai_parse.detail_url(card["jan_code"]) if is_bandai else tta_parse.detail_url(code),
        "price": card.get("price") if is_bandai else None,
        "category": card.get("category") or None,
        "types": None,
        "types_count": None,
        "age": None,
        "detail_on": None,
        "detail_release_text": None,
        "detail_fail": 0,
        "schedule": [],
        "notices": [],
        "first_seen": today,
        "initial": initial,
        "history": [],
    }


def check_month(maker: str, ym: str, parsed: dict, items: dict, cfg: dict, required: bool) -> bool:
    """1か月分の一覧の歯止め。required(当月)でなければ、未公開(別の月・0件)は False を返して飛ばす。"""
    if parsed["ym"] != ym:
        if required:
            raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の一覧に別の月({parsed['ym']})が返りました")
        return False
    cards = [c for g in parsed["groups"] for c in g["items"]]
    if not cards:
        if required:
            raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の一覧が0件です")
        known_future = sum(1 for it in items.values() if it["maker"] == maker
                           for e in it.get("schedule") or [] if e["ym"] == ym and not e.get("gone_since"))
        if known_future >= int(cfg.get("month_drop_min", 20)):
            raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の一覧が0件になりました(記録済み{known_future}件)")
        # 先の月は1〜数件だけ先出しされ、取り下げで0件になることがある(2026-12-29 タカラトミーアーツの2027年2月、1件→0件)。
        # 少ないときは止めずに反映し、記録済みの分は「公式スケジュールから外れた」にする。記録も無ければ未公開として飛ばす
        return known_future > 0
    if len(cards) > int(cfg.get("max_month_items", 400)):
        raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の件数が多すぎます({len(cards)}件)")
    known = sum(1 for it in items.values() if it["maker"] == maker
                for e in it.get("schedule") or [] if e["ym"] == ym and not e.get("gone_since"))
    if known >= int(cfg.get("month_drop_min", 20)) and len(cards) < known * float(cfg.get("month_drop_ratio", 0.5)):
        raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の件数が急減しました(記録済み{known}件→{len(cards)}件)")
    bad = 0
    for g in parsed["groups"]:
        wk = weeks.parse_week(maker, ym, g["label"])
        for c in g["items"]:
            if not wk["known"] or not c["name"] or (maker == "bandai" and c.get("price") is None):
                bad += 1
    if len(cards) >= int(cfg.get("parse_fail_min_items", 10)) and bad / len(cards) > float(cfg.get("max_parse_fail_ratio", 0.3)):
        raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}で読めない商品が多すぎます({bad}/{len(cards)}件)。書式が変わった可能性")
    return True


def apply_month(maker: str, ym: str, parsed: dict, items: dict, today: str, initial: bool, track_gone: bool,
                result: dict) -> None:
    """1か月分の一覧を items(メモリ上の全件)に反映する。"""
    seen: set[str] = set()
    for g in parsed["groups"]:
        wk = weeks.parse_week(maker, ym, g["label"])
        if wk["shifted"]:
            result["warnings"].append(f"{MAKER_NAME[maker]} {g['label']}: 月曜ではないため、その週の月曜に寄せました")
        for card in g["items"]:
            iid = item_id(maker, card["code"])
            if iid in seen:
                continue  # 同じ月に同じ商品が2回並ぶことは想定外。先の見出しを採る
            seen.add(iid)
            entry = {"ym": ym, "label": g["label"], "week": wk["week"], "tbd": wk["tbd"],
                     "resale": bool(card.get("resale")), "first_seen": today, "last_seen": today, "gone_since": None}
            item = items.get(iid)
            if item is None:
                item = new_item(maker, card, today, initial)
                item["schedule"].append(entry)
                items[iid] = item
                result["new"].setdefault(maker, []).append(iid)
                result["touched"].add(iid)
                continue
            changed = False
            cur = next((e for e in item["schedule"] if e["ym"] == ym), None)
            if cur is None:
                item["schedule"].append(entry)
                item["schedule"].sort(key=lambda e: e["ym"])
                if not initial:
                    note_history(item, today, f"{'再入荷として' if entry['resale'] else ''}公式スケジュールの{ym_label(ym)}"
                                              f"（{label_text(entry)}）に掲載")
                changed = True
            else:
                if cur.get("label") != entry["label"]:
                    note_history(item, today, f"発売週の変更（{ym_label(ym)}）: {label_text(cur)} → {label_text(entry)}")
                    cur.update({"label": entry["label"], "week": entry["week"], "tbd": entry["tbd"]})
                    changed = True
                if cur.get("gone_since"):
                    note_history(item, today, f"公式スケジュールの{ym_label(ym)}に再び掲載")
                    cur["gone_since"] = None
                    changed = True
                if bool(cur.get("resale")) != entry["resale"]:
                    cur["resale"] = entry["resale"]
                    changed = True
                cur["last_seen"] = today
            if maker == "bandai":
                if card.get("price") is not None and item.get("price") != card["price"]:
                    if item.get("price") is not None:
                        note_history(item, today, f"価格: {item['price']:,}円 → {card['price']:,}円")
                    item["price"] = card["price"]
                    changed = True
                if card.get("category") and item.get("category") != card["category"]:
                    item["category"] = card["category"]
                    changed = True
            if card["name"] and item.get("name") != card["name"]:
                note_history(item, today, "商品名の変更")
                item["name"] = card["name"]
                changed = True
            if changed:
                result["changed"].add(iid)
            result["touched"].add(iid)
    if track_gone:
        for iid, item in items.items():
            if item["maker"] != maker or iid in seen:
                continue
            for e in item.get("schedule") or []:
                if e["ym"] == ym and not e.get("gone_since"):
                    e["gone_since"] = today
                    note_history(item, today, f"公式スケジュールの{ym_label(ym)}（{label_text(e)}）から外れた")
                    result["gone"].append(iid)
                    result["changed"].add(iid)


# ---------------------------------------------------------------------------
# 詳細・おしらせの反映
# ---------------------------------------------------------------------------

def apply_detail(item: dict, facts: dict, today: str) -> None:
    item["detail_on"] = today
    item["detail_fail"] = 0
    item["detail_release_text"] = facts.get("release_text")
    if facts.get("types"):
        item["types"], item["types_count"] = facts["types"], facts.get("types_count")
    if item["maker"] == "bandai":
        if facts.get("age"):
            item["age"] = facts["age"]
        if item.get("price") is None and facts.get("price") is not None:
            item["price"] = facts["price"]
    else:
        if facts.get("price") is not None:
            if item.get("price") is not None and item["price"] != facts["price"]:
                note_history(item, today, f"価格: {item['price']:,}円 → {facts['price']:,}円")
            item["price"] = facts["price"]
        if facts.get("jan"):
            item["jan"] = facts["jan"]


def detail_ok(facts: dict) -> bool:
    """詳細から最低限の事実(価格か発売時期)が取れたか。"""
    return facts.get("price") is not None or bool(facts.get("release_text"))


def apply_notices(notices: list[dict], items: dict, today: str, result: dict) -> None:
    by_name: dict[str, list[str]] = {}
    for iid, it in items.items():
        if it["maker"] == "tta":
            by_name.setdefault(norm_name(it["name"]), []).append(iid)
    for n in notices:
        for name in n.get("names") or []:
            for iid in by_name.get(norm_name(name), []):
                it = items[iid]
                if any(x["url"] == n["url"] for x in it.get("notices") or []):
                    continue
                it.setdefault("notices", []).append({"title": n["title"], "url": n["url"], "first_seen": today})
                note_history(it, today, "公式の延期のお知らせを確認")
                result["changed"].add(iid)
                result["notices"].append(iid)


# ---------------------------------------------------------------------------
# 実行
# ---------------------------------------------------------------------------

def empty_result() -> dict:
    return {"new": {}, "changed": set(), "touched": set(), "gone": [], "notices": [], "warnings": [],
            "details": 0, "detail_failed": [], "months": []}


def detail_queue(items: dict, touched: set[str], cfg: dict) -> list[str]:
    """詳細を取る順: 一覧に載っていて詳細未取得(失敗が max_detail_fail 回未満)のもの。発売の近い順。"""
    max_fail = int(cfg.get("max_detail_fail", 3))
    todo = []
    for iid in touched:
        it = items[iid]
        if it.get("detail_on") or int(it.get("detail_fail") or 0) >= max_fail:
            continue
        e = primary_entry(it) or {}
        todo.append(((e.get("week") or "9999"), e.get("ym") or "", iid))
    return [iid for *_, iid in sorted(todo)]


def check_details(n_tried: int, n_bad: int, cfg: dict) -> None:
    if n_tried >= int(cfg.get("detail_fail_min", 10)) and n_bad / n_tried > float(cfg.get("max_parse_fail_ratio", 0.3)):
        raise CrawlAbort(f"詳細ページを読めない商品が多すぎます({n_bad}/{n_tried}件)。書式が変わった可能性")


class Source:
    """HTMLの取得元。ネットワーク(Getter)か、生HTMLのフォルダ(backfill.py と同じ並び)。"""

    def __init__(self, getter: Getter | None = None, raw_dir: Path | None = None, since: dict | None = None):
        self.getter, self.raw = getter, Path(raw_dir) if raw_dir else None
        self.since = since or {}

    def list_html(self, maker: str, ym: str) -> str | None:
        if ym < self.since.get(maker, ""):
            return None
        if self.raw:
            p = self.raw / "lists" / f"{maker}-{ym}.html"
            return p.read_text(encoding="utf-8") if p.exists() else None
        return self.getter.get(PARSERS[maker].list_url(ym))

    def detail_html(self, maker: str, key: str) -> str | None:
        if self.raw:
            p = self.raw / "details" / f"{maker}-{key}.html"
            return p.read_text(encoding="utf-8") if p.exists() else None
        return self.getter.get(PARSERS[maker].detail_url(key))

    def notices_html(self) -> str | None:
        if self.raw:
            p = self.raw / "notices" / "tta-gacha.html"
            return p.read_text(encoding="utf-8") if p.exists() else None
        return self.getter.get(tta_parse.NOTICE_PAGE)

    def can_fetch(self) -> bool:
        return self.raw is not None or self.getter.remaining() > 0


def detail_key(item: dict) -> str:
    if item["maker"] == "bandai":
        m = re.search(r"jan_code=(\d+)", item.get("link") or "")
        return m.group(1) if m else item["code"] + "000"
    return item["code"]


def run(source: Source, store: Store, today: datetime.date, cfg: dict, months: list[str] | None = None,
        initial: bool = False, track_gone: bool = True, max_details: int | None = None) -> dict:
    """取得→検査→反映。歯止めに当たれば CrawlAbort(ファイルは1つも書かない)。"""
    items = store.load_all()
    before = json.dumps(items, ensure_ascii=False, sort_keys=True)
    tstr = today.isoformat()
    result = empty_result()
    months = months or months_for(today, cfg)
    cur = today.strftime("%Y-%m")
    for ym in months:
        for maker in MAKERS:
            html = source.list_html(maker, ym)
            if html is None:
                continue
            try:
                parsed = PARSERS[maker].parse_list(html)
            except PARSERS[maker].ParseError as e:
                if ym == cur and not initial:
                    raise CrawlAbort(f"{MAKER_NAME[maker]} {ym_label(ym)}の一覧を読めません({e})") from e
                result["warnings"].append(f"{MAKER_NAME[maker]} {ym_label(ym)}: 一覧を読めないため飛ばしました({e})")
                continue
            if not check_month(maker, ym, parsed, items, cfg, required=(ym == cur and not initial)):
                continue
            apply_month(maker, ym, parsed, items, tstr, initial, track_gone, result)
            result["months"].append(f"{maker}:{ym}:{parsed['cards']}")
    # おしらせ(延期)。読めなくても全体は止めない
    try:
        nh = source.notices_html()
        if nh:
            apply_notices(tta_parse.parse_notices(nh), items, tstr, result)
    except BlockedError:
        raise
    except Exception as e:  # noqa: BLE001
        result["warnings"].append(f"タカラトミーアーツのおしらせ欄を読めませんでした({e})")
    # 詳細
    limit = int(cfg.get("max_details", 80)) if max_details is None else max_details
    tried = bad = 0
    for iid in detail_queue(items, result["touched"], cfg)[:limit]:
        if not source.can_fetch():
            break
        it = items[iid]
        try:
            html = source.detail_html(it["maker"], detail_key(it))
        except BlockedError:
            raise
        except Getter.LimitReached:
            break
        except Exception as e:  # noqa: BLE001  1件の失敗では止めない(翌日に取り直す)
            it["detail_fail"] = int(it.get("detail_fail") or 0) + 1
            result["detail_failed"].append(iid)
            result["changed"].add(iid)
            result["warnings"].append(f"{iid}: 詳細の取得に失敗({e})")
            continue
        if html is None:
            continue
        tried += 1
        try:
            facts = PARSERS[it["maker"]].parse_detail(html)
        except PARSERS[it["maker"]].ParseError:
            facts = {}
        if not detail_ok(facts):
            bad += 1
            it["detail_fail"] = int(it.get("detail_fail") or 0) + 1
            result["detail_failed"].append(iid)
        else:
            apply_detail(it, facts, tstr)
            result["details"] += 1
        result["changed"].add(iid)
    check_details(tried, bad, cfg)
    # 書き込み(歯止めを全部通ってから)
    new_ids = {i for v in result["new"].values() for i in v}
    to_save = new_ids | result["changed"]
    after = {i: items[i] for i in to_save}
    for iid in sorted(after):
        store.save(after[iid])
    result["saved"] = len(after)
    result["unchanged"] = before == json.dumps(items, ensure_ascii=False, sort_keys=True)
    return result


def summarize(result: dict, requests: int | None = None) -> dict:
    out = {
        "new": {MAKER_NAME[k]: len(v) for k, v in result["new"].items()},
        "changed": len(result["changed"]),
        "gone": len(result["gone"]),
        "notices": len(result["notices"]),
        "details": result["details"],
        "detail_failed": len(result["detail_failed"]),
        "months": result["months"],
        "warnings": result["warnings"][:30],
        "saved": result.get("saved", 0),
    }
    if requests is not None:
        out["requests"] = requests
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ガチャポチ(バンダイ・タカラトミーアーツ)の巡回")
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--import-raw", help="backfill.py の生HTMLフォルダを取り込む(初期データ用)")
    ap.add_argument("--since", nargs="*", default=[], metavar="MAKER:YYYY-MM",
                    help="--import-raw で取り込む最初の月(例 tta:2025-07。週の見出しが無い古い月を除くため)")
    ap.add_argument("--offline", help="生HTMLフォルダを取得結果の代わりに使う日次巡回(ネットワークなし)")
    ap.add_argument("--today", help="今日の日付(YYYY-MM-DD。テスト用)")
    ap.add_argument("--user-agent", help="UAの上書き(公開前の手元確認用。偽装UAには使わない)")
    ap.add_argument("--summary-file", default=str(ROOT / "data" / "run_summary.json"),
                    help="通知用の実行結果(gitには入れない)")
    args = ap.parse_args(argv)
    cfg = CONFIG.get("crawl", {})
    store = Store(Path(args.data_dir))
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.datetime.now(JST).date()
    getter = None
    try:
        if args.import_raw:
            raw = Path(args.import_raw)
            months = sorted({p.stem.split("-", 1)[1] for p in (raw / "lists").glob("*.html")})
            since = dict(x.split(":", 1) for x in args.since)
            result = run(Source(raw_dir=raw, since=since), store, today, cfg, months=months, initial=True,
                         track_gone=False, max_details=100000)
        elif args.offline:
            result = run(Source(raw_dir=Path(args.offline)), store, today, cfg)
        else:
            interval = max(6.0, float(cfg.get("request_interval", 7)))
            getter = Getter(interval, int(cfg.get("max_requests", 90)),
                            args.user_agent or cfg.get("user_agent") or "GachaPochi/1.0 (+https://gacha.netaful.jp/)")
            result = run(Source(getter=getter), store, today, cfg)
    except BlockedError as e:
        print(f"::error::ブロックされたため停止しました(status={e.status})。回避せず運営者に報告してください: {e}")
        return 1
    except CrawlAbort as e:
        print(f"::error::歯止めで停止しました(データは変更していません): {e}")
        return 1
    for w in result["warnings"]:
        print(f"::warning::{w}")
    summary = summarize(result, getter.count if getter else None)
    print(json.dumps(summary, ensure_ascii=False))
    if not args.import_raw and args.summary_file:
        atomic_write_text(Path(args.summary_file), json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
