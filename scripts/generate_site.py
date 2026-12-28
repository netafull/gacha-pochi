#!/usr/bin/env python3
"""data/items/*.json から docs/ 一式を生成する静的サイトジェネレータ(ガチャポチ gacha.netaful.jp)。

100均ポチ・キャンペーンポチの骨格(ページ外枠・CSS・広告枠・検索・パンくず・sitemap・robots・feed.json)を踏襲。
ページ: トップ(今週・来週・新着・週未定)・週別(/week/)・月別(/archive/)・メーカー別(/maker/)・価格帯別(/price/)・
個別(/items/<ID>/)・検索・このサイトについて。

表示するのは事実(シリーズ名・メーカー・税込価格・発売週・全◯種・対象年齢・JAN/品番・公式リンク)だけ。
公式の説明文と画像は載せない(保存もしていない)。アイコンは当サイトのカプセルのドット絵(価格帯で色分け)。
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import weeks  # noqa: E402
from crawl import load_all, primary_entry  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
JST = datetime.timezone(datetime.timedelta(hours=9))
DOCS = ROOT / "docs"
ICON_SRC = ROOT / "static" / "icons" / "capsule"
MAKER_ORDER = ("bandai", "tta")
PRICE_BAND_ROWS_MAX = 500

SERIES_INDEX_HTML = (
    '<nav class="sites"><span class="lbl">ポチシリーズ一覧：</span>\n'
    '<a href="https://pochi.netaful.jp/">ポチフル</a>\n</nav>'
)

AI_TRAINING_BOTS = ["GPTBot", "CCBot", "Google-Extended", "Applebot-Extended", "anthropic-ai", "ClaudeBot",
                    "Bytespider", "meta-externalagent", "cohere-training-data-crawler", "Diffbot", "Omgilibot"]


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def safe_http_url(url) -> str:
    if not isinstance(url, str):
        return ""
    u = url.strip()
    return u if re.match(r"https?://", u, re.I) and not re.search(r"[\x00-\x20]", u) else ""


def site_url() -> str:
    return CONFIG.get("site_url", "")


def has_asset(name: str) -> bool:
    return (DOCS / "assets" / name).is_file()


def maker_cfg(maker: str) -> dict:
    return CONFIG["makers"][maker]


def maker_name(maker: str) -> str:
    return maker_cfg(maker)["name"]


# ---------------------------------------------------------------------------
# データの見せ方
# ---------------------------------------------------------------------------

def jp_date(d: datetime.date) -> str:
    return f"{d.year}年{d.month}月{d.day}日"


def ym_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{int(y)}年{int(m)}月"


def item_path(item: dict) -> str:
    return f"items/{item['id']}/"


def price_text(item: dict) -> str:
    return f"{item['price']:,}円" if item.get("price") is not None else "価格未取得"


def code_label(item: dict) -> str:
    return maker_cfg(item["maker"])["code_label"]


def live_entries(item: dict) -> list[dict]:
    return [e for e in item.get("schedule") or [] if not e.get("gone_since")]


def entry_text(e: dict) -> str:
    """公式表記＋当サイトの換算(週があれば)。"""
    label = e.get("label") or f"{ym_label(e['ym'])}（週の記載なし）"
    if e.get("week"):
        return f"{label}（{weeks.week_range_label(e['week'])}の週）"
    return label


def release_short(item: dict) -> str:
    e = primary_entry(item)
    if not e:
        return "発売時期不明"
    if e.get("week"):
        mon = datetime.date.fromisoformat(e["week"])
        return f"{mon.month}月{mon.day}日の週"
    if e.get("tbd"):
        return f"{ym_label(e['ym'])}・週未定"
    return ym_label(e["ym"])


def sort_key(item: dict):
    e = primary_entry(item) or {}
    return (e.get("week") or (e.get("ym", "0000-00") + "-99"), e.get("ym", ""), MAKER_ORDER.index(item["maker"]),
            item["name"])


def sort_items(items: list[dict], reverse: bool = True) -> list[dict]:
    return sorted(items, key=sort_key, reverse=reverse)


def band_of(value: int | None) -> dict | None:
    if value is None:
        return None
    for b in CONFIG["price_bands"]:
        if value >= b["min"] and (b["max"] is None or value <= b["max"]):
            return b
    return None


def icon_of(item: dict) -> str:
    b = band_of(item.get("price"))
    return b["slug"] if b else "none"


def lastmod(item: dict) -> str:
    cands = [item.get("first_seen") or ""] + [h["date"] for h in item.get("history") or []] + [item.get("detail_on") or ""]
    return max(x for x in cands if x) if any(cands) else ""


# ---------------------------------------------------------------------------
# CSS・広告・外枠
# ---------------------------------------------------------------------------

CSS = """
:root { --bg: #f8f7f6; --card: #ffffff; --text: #1f1d1c; --muted: #67615d; --accent: __ACCENT__; --line: #e6e1dd; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161312; --card: #201c1a; --text: #ece8e6; --muted: #a39b96; --line: #3a3330; --accent: __ACCENT_DARK__; }
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: var(--bg); color: var(--text); font-family: "Hiragino Sans", "Noto Sans JP", sans-serif; line-height: 1.6; }
a { color: inherit; }
header { padding: 24px 16px 12px; max-width: 980px; margin: 0 auto; }
header h1 a, header .site-title a { text-decoration: none; font-size: 22px; display: inline-flex; align-items: center; gap: 8px; }
header h1 img, header .site-title img { width: 44px; height: 44px; }
header .site-title { font-size: 2em; font-weight: 700; }
header p { color: var(--muted); font-size: 13px; margin-top: 4px; }
nav.gnav { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
nav.gnav a { text-decoration: none; padding: 5px 12px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); font-size: 13px; }
nav.gnav a:hover { border-color: var(--accent); }
nav.crumbs { font-size: 12px; color: var(--muted); margin-top: 8px; }
nav.crumbs a { text-decoration: none; color: var(--accent); }
.sites { margin-top: 10px; display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.sites .lbl { font-size: 12px; color: var(--muted); }
.sites a { font-size: 12px; padding: 3px 10px; border-radius: 999px; border: 1px solid var(--line);
  background: var(--card); text-decoration: none; }
main { max-width: 980px; margin: 0 auto; padding: 8px 16px 48px; }
h2, h1.pt { font-size: 18px; padding-left: 10px; border-left: 4px solid var(--accent); margin: 24px 0 12px; }
h3.sub { font-size: 15px; margin: 18px 0 8px; }
.lead { color: var(--muted); font-size: 13px; margin: 4px 0 10px; }
.grid { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.item { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; align-items: start;
  background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 12px; text-decoration: none; }
.item:hover { border-color: var(--accent); }
.item-body { min-width: 0; }
.item .t { font-size: 14px; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
  overflow: hidden; }
.item .price { margin-top: 4px; font-size: 13px; font-weight: 700; color: var(--accent); }
.item .meta { font-size: 11px; color: var(--muted); }
.badge { display: inline-block; font-size: 11px; padding: 0 6px; border-radius: 4px; border: 1px solid var(--line);
  color: var(--muted); margin-left: 4px; font-weight: 500; white-space: nowrap; }
.badge.warn { border-color: var(--accent); color: var(--accent); }
.cap-icon { width: 48px; height: 48px; flex-shrink: 0; image-rendering: pixelated; }
.more { margin: 14px 0; font-size: 14px; }
.more a { color: var(--accent); }
.monthlist { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.monthlist a { text-decoration: none; padding: 8px 12px; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; font-size: 13px; }
.monthlist a:hover, .monthlist a.now { border-color: var(--accent); }
.monthlist .n { color: var(--muted); font-size: 12px; margin-left: 6px; }
.tablewrap { overflow-x: auto; background: var(--card); border: 1px solid var(--line); border-radius: 10px; }
table.list { width: 100%; border-collapse: collapse; font-size: 13px; }
table.list th, table.list td { border-bottom: 1px solid var(--line); text-align: left; padding: 7px 8px; vertical-align: top; }
table.list th { color: var(--muted); font-weight: 500; white-space: nowrap; background: var(--bg); }
table.list td.num, table.list td.code, table.list td.d, table.list td.mk { white-space: nowrap; }
table.list td.code { font-family: ui-monospace, "SFMono-Regular", Menlo, monospace; }
table.list a { color: var(--accent); text-decoration: none; }
.detail { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin-top: 12px; }
.detail h1 { font-size: 20px; display: flex; align-items: center; gap: 12px; }
.detail h1 .cap-icon { width: 64px; height: 64px; }
.detail h2 { margin: 18px 0 6px; font-size: 15px; padding: 0; border: 0; }
.detail table.facts { border-collapse: collapse; font-size: 13px; margin-top: 10px; max-width: 620px; width: 100%; }
.detail table.facts th, .detail table.facts td { border-bottom: 1px solid var(--line); text-align: left; padding: 6px 4px; }
.detail table.facts th { color: var(--muted); font-weight: 500; width: 30%; }
.detail .note { font-size: 12px; color: var(--muted); margin-top: 8px; }
.detail ul.note { padding-left: 1.2em; }
.detail a { color: var(--accent); }
.detail .tablewrap { border: 0; border-radius: 0; }
ul.rel { list-style: none; display: grid; gap: 4px 16px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  font-size: 13px; margin-top: 6px; }
ul.rel a { color: var(--accent); text-decoration: none; }
ul.rel .n { color: var(--muted); font-size: 12px; margin-left: 4px; }
ul.links { list-style: none; display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
ul.links a { display: inline-block; text-decoration: none; padding: 5px 10px; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; font-size: 13px; }
ul.links a:hover { border-color: var(--accent); }
.official { display: inline-block; margin-top: 12px; padding: 8px 16px; border-radius: 8px; border: 1px solid var(--accent);
  text-decoration: none; font-size: 14px; }
.weeknav { display: flex; justify-content: space-between; gap: 8px; font-size: 13px; margin: 10px 0; }
.weeknav a { color: var(--accent); text-decoration: none; }
.searchbox { margin: 12px 0; }
.searchbox input { width: 100%; font-size: 15px; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--line);
  background: var(--card); color: var(--text); font-family: inherit; }
.filters { display: flex; gap: 12px; flex-wrap: wrap; font-size: 13px; color: var(--muted); }
.filters select { font-size: 13px; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--line); background: var(--card);
  color: var(--text); font-family: inherit; }
#search-status { font-size: 12px; color: var(--muted); margin: 6px 0; }
.about-body p { margin-top: 10px; font-size: 14px; }
.about-body h2 { font-size: 16px; }
.about-body ul { margin: 8px 0 0 1.2em; font-size: 14px; }
.about-body a { color: var(--accent); }
.about { max-width: 980px; margin: 40px auto 0; padding: 20px 16px 0; border-top: 1px solid var(--line);
  color: var(--muted); font-size: 13px; line-height: 1.9; }
.about h2 { font-size: 14px; border-left-width: 3px; margin-bottom: 8px; color: var(--text); }
.about a { color: var(--accent); }
.empty { color: var(--muted); font-size: 14px; padding: 12px 0; }
footer { max-width: 980px; margin: 0 auto; padding: 16px; color: var(--muted); font-size: 12px; border-top: 1px solid var(--line); }
footer a { color: inherit; }
/* 手動のAdSense広告枠。設定が空の間は何も出力しない(width:100%必須、未充填は畳む) */
.ad-slot { width: 100%; max-width: 960px; margin: 16px auto; background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; padding: 12px; text-align: center; }
.ad-slot:has(ins[data-ad-status="unfilled"]) { display: none; }
.grid > .ad-slot { max-width: none; margin: 0; }
@media (min-width: 700px) { .cap-icon { width: 56px; height: 56px; } }
"""


def css_version() -> str:
    """CSSの中身のハッシュ(変えたときにブラウザのキャッシュを確実に切り替えるため)。"""
    import hashlib
    return hashlib.sha256(build_css().encode("utf-8")).hexdigest()[:10]


def build_css() -> str:
    return (CSS.replace("__ACCENT__", CONFIG.get("site_accent") or "#D84315")
            .replace("__ACCENT_DARK__", CONFIG.get("site_accent_dark") or "#FFAB91"))


ADS_EVERY = 12
ADS_MAX_PER_GRID = 3


def render_ad_slot() -> str:
    """手動設置のディスプレイ広告。adsense_client_id / adsense_ad_slot のどちらかが空なら何も出さない。"""
    ad_slot = CONFIG.get("adsense_ad_slot", "")
    adsense_id = CONFIG.get("adsense_client_id", "")
    if not ad_slot or not adsense_id:
        return ""
    return f"""<div class="ad-slot">
<ins class="adsbygoogle" style="display:block" data-ad-client="{esc(adsense_id)}" data-ad-slot="{esc(ad_slot)}"
     data-ad-format="rectangle" data-full-width-responsive="true"></ins>
</div>"""


AD_JS = """
<script>
function syncAds() {
  document.querySelectorAll("ins[data-ad-slot]").forEach(function (ins) {
    if (ins.dataset.pushed) return;
    if (ins.offsetParent === null) { ins.classList.remove("adsbygoogle"); return; }
    ins.classList.add("adsbygoogle");
    ins.dataset.pushed = "1";
    (window.adsbygoogle = window.adsbygoogle || []).push({});
  });
}
syncAds();
</script>
"""


def disclosure_text() -> str:
    """フッター開示文(ポチ共通の統一文。2026-11-23)。実際に使っているものだけを書く。"""
    ads = bool(CONFIG.get("adsense_client_id"))
    ga = bool(CONFIG.get("ga_measurement_id"))
    if ads and ga:
        return "当サイトはGoogle AdSenseを掲載し、Googleアナリティクスを使っています。いずれもCookieを使うことがあります。"
    if ga:
        return "Googleアナリティクス（Cookie）を利用しています。"
    if ads:
        return "当サイトはGoogle AdSenseを掲載しています。Cookieを使うことがあります。"
    return ""


GNAV = ('<nav class="gnav"><a href="/">今週・来週</a><a href="/week/">週別</a><a href="/archive/">月別</a>'
        '<a href="/maker/">メーカー別</a><a href="/price/">価格帯別</a><a href="/search/">検索</a>'
        '<a href="/about/">このサイトについて</a></nav>')


def companies_text() -> str:
    return "・".join(maker_cfg(m)["company"] for m in MAKER_ORDER)


def page_shell(title: str, description: str, body: str, path: str, extra_head: str = "",
               header_ad: bool = False, is_top: bool = False) -> str:
    canonical = site_url() + path
    page_title = (f'{esc(title)}｜{esc(CONFIG["site_title"])}' if title != CONFIG["site_title"]
                  else esc(CONFIG.get("top_title") or title))
    ga_id = CONFIG.get("ga_measurement_id")
    ga_tag = ""
    if ga_id:  # 未設定(空)の間はタグを出さない
        ga_tag = (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(ga_id)}"></script>\n'
                  "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
                  f"gtag('js',new Date());gtag('config','{esc(ga_id)}');</script>")
    adsense_id = CONFIG.get("adsense_client_id", "")
    adsense_tag = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                   f'adsbygoogle.js?client={esc(adsense_id)}" crossorigin="anonymous"></script>' if adsense_id else "")
    ad_js = AD_JS if adsense_id and CONFIG.get("adsense_ad_slot") else ""
    header_ad_html = render_ad_slot() if header_ad else ""

    logo_img = '<img src="/assets/logo.png" alt="" width="44" height="44">' if has_asset("logo.png") else ""
    icon_tags = []
    if has_asset("favicon.png"):
        icon_tags.append('<link rel="icon" type="image/png" sizes="96x96" href="/assets/favicon.png">')
    if has_asset("apple-touch-icon.png"):
        icon_tags.append('<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">')
    ogp_tags = []
    if has_asset("ogp.jpg"):
        ogp_tags = [f'<meta property="og:image" content="{esc(site_url())}assets/ogp.jpg">',
                    '<meta property="og:image:width" content="1200">', '<meta property="og:image:height" content="630">',
                    '<meta name="twitter:card" content="summary_large_image">']

    related = CONFIG.get("related_sites") or []
    links = "\n".join(f'<a href="{esc(s["url"])}">{esc(s["name"])}'
                      + (f'<span class="lbl"> {esc(s["desc"])}</span>' if s.get("desc") else "") + "</a>"
                      for s in related)
    related_html = f'<nav class="sites"><span class="lbl">関連サイト</span>\n{links}\n</nav>' if related else ""
    disclosure = disclosure_text()
    site_name = f'<a href="/">{logo_img}{esc(CONFIG["site_title"])}</a>'
    site_head = f"<h1>{site_name}</h1>" if is_top else f'<div class="site-title">{site_name}</div>'

    out = f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page_title}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
{ga_tag}
{adsense_tag}
{chr(10).join(icon_tags)}
<meta property="og:type" content="website">
<meta property="og:title" content="{page_title}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(CONFIG['site_title'])}">
<meta property="og:locale" content="ja_JP">
{chr(10).join(ogp_tags)}
<link rel="stylesheet" href="/style.css?v={css_version()}">
{extra_head}
</head>
<body>
<header>
{site_head}
<p>{esc(CONFIG["site_tagline"])}</p>
{GNAV}
</header>
{header_ad_html}
<main>
{body}
</main>
<footer>
発売時期は公式の発売スケジュールの表記（週単位）で、地域や店舗によって異なります。延期・変更されることがあります。価格・内容は取得した時点のものです。最新の情報は公式サイトでご確認ください。
当サイトは{esc(companies_text())}とは関係のない非公式サイトです。
{disclosure}
｜ <a href="/about/">このサイトについて</a>
{related_html}
{SERIES_INDEX_HTML}
</footer>
{ad_js}
</body>
</html>
"""
    if adsense_id:
        out = re.sub(r'<a (?![^>]*data-google-vignette)', '<a data-google-vignette="false" ', out)
    return out


def breadcrumb_ld(crumbs: list[tuple[str, str]]) -> str:
    data = {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": site_url() + p}
                                for i, (n, p) in enumerate(crumbs, 1)]}
    return ('<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
            + "</script>")


def breadcrumb_nav(crumbs: list[tuple[str, str]]) -> str:
    parts = [f'<a href="/{esc(p)}">{esc(n)}</a>' for n, p in crumbs[:-1]]
    if crumbs:
        parts.append(f'<span aria-current="page">{esc(crumbs[-1][0])}</span>')
    return '<nav class="crumbs" aria-label="パンくずリスト">' + " &gt; ".join(parts) + "</nav>"


def list_page(title: str, h1: str, description: str, path: str, crumbs, body: str, lead: str = "") -> str:
    lead_html = f'<p class="lead">{esc(lead)}</p>' if lead else ""
    inner = f'<h1 class="pt">{esc(h1)}</h1>\n{breadcrumb_nav(crumbs)}\n{lead_html}\n{body}'
    return page_shell(title, description, inner, path, extra_head=breadcrumb_ld(crumbs), header_ad=True)


# ---------------------------------------------------------------------------
# 部品
# ---------------------------------------------------------------------------

def icon_img(item: dict) -> str:
    return f'<img class="cap-icon" src="/icons/capsule/{icon_of(item)}.svg" alt="" width="48" height="48" loading="lazy">'


def badges(item: dict, entry: dict | None = None) -> str:
    out = []
    e = entry or primary_entry(item) or {}
    if e.get("resale"):
        out.append('<span class="badge">再入荷</span>')
    if item.get("notices"):
        out.append('<span class="badge warn">延期のお知らせあり</span>')
    elif e.get("gone_since"):
        out.append('<span class="badge warn">スケジュールから外れています</span>')
    return "".join(out)


def render_card(item: dict, entry: dict | None = None) -> str:
    e = entry or primary_entry(item) or {}
    types = f"・{item['types']}" if item.get("types") else ""
    when = e.get("label") or release_short(item)
    return f"""<a class="item" href="/{item_path(item)}">{icon_img(item)}<div class="item-body">
<div class="meta">{esc(maker_name(item['maker']))}・{esc(when)}{badges(item, e)}</div>
<div class="t">{esc(item['name'])}</div>
<div class="price">{esc(price_text(item))}{esc(types)}</div></div></a>"""


def render_grid(pairs: list[tuple[dict, dict | None]], with_ads: bool = True) -> str:
    parts, ads = [], 0
    for i, (it, e) in enumerate(pairs):
        if with_ads and i and i % ADS_EVERY == 0 and ads < ADS_MAX_PER_GRID:
            slot = render_ad_slot()
            if slot:
                parts.append(slot)
                ads += 1
        parts.append(render_card(it, e))
    return '<div class="grid">\n' + "\n".join(parts) + "\n</div>"


def render_table(pairs: list[tuple[dict, dict | None]], show_when: bool = True) -> str:
    rows = []
    for it, e in pairs:
        e = e or primary_entry(it) or {}
        when = f'<td class="d">{esc(e.get("label") or release_short(it))}</td>' if show_when else ""
        rows.append(f'<tr>{when}<td class="mk">{esc(maker_name(it["maker"]))}</td>'
                    f'<td><a href="/{item_path(it)}">{esc(it["name"])}</a>{badges(it, e)}</td>'
                    f'<td class="num">{esc(price_text(it))}</td><td class="num">{esc(it.get("types") or "－")}</td></tr>')
    head = ("<th>発売時期（公式）</th>" if show_when else "") + "<th>メーカー</th><th>シリーズ名</th><th>税込価格</th><th>種類数</th>"
    return (f'<div class="tablewrap"><table class="list"><thead><tr>{head}</tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody></table></div>")


def week_pairs(items: list[dict]) -> dict[str, list[tuple[dict, dict]]]:
    """週(月曜) → [(商品, その週の掲載)]。外れた掲載は除く。"""
    out: dict[str, list] = defaultdict(list)
    for it in items:
        for e in live_entries(it):
            if e.get("week"):
                out[e["week"]].append((it, e))
    for k in out:
        out[k].sort(key=lambda p: (MAKER_ORDER.index(p[0]["maker"]), p[0]["name"]))
    return out


def month_pairs(items: list[dict]) -> dict[str, list[tuple[dict, dict]]]:
    """公式の掲載月 → [(商品, その月の掲載)]。外れた掲載も「外れた」印つきで残す。"""
    out: dict[str, list] = defaultdict(list)
    for it in items:
        for e in it.get("schedule") or []:
            out[e["ym"]].append((it, e))
    return out


RELATED_MAX = 8


def unweek_pools(items: list[dict]) -> dict[tuple, list[tuple[dict, dict]]]:
    """週の無い掲載(週未定・週の記載なし)の関連用の束: (メーカー, 月, 未定か) → [(商品, 掲載)](名前順)。"""
    out: dict[tuple, list] = defaultdict(list)
    for it in items:
        for e in live_entries(it):
            if not e.get("week"):
                out[(it["maker"], e["ym"], bool(e.get("tbd")))].append((it, e))
    for k in out:
        out[k].sort(key=lambda p: p[0]["name"])
    return out


def neighbors(pool: list[tuple[dict, dict]], item: dict, n: int = RELATED_MAX) -> list[tuple[dict, dict]]:
    """束の中で item の次から順に n 件(末尾まで行ったら先頭へ戻る)。決まった数件だけにリンクが集まらないよう、
    並びの隣どうしを結ぶ。同じ商品は除く。"""
    ids = [p[0]["id"] for p in pool]
    start = ids.index(item["id"]) + 1 if item["id"] in ids else 0
    out, seen = [], {item["id"]}
    for i in range(len(pool)):
        p = pool[(start + i) % len(pool)]
        if p[0]["id"] in seen:
            continue
        seen.add(p[0]["id"])
        out.append(p)
        if len(out) >= n:
            break
    return out


def week_list_text(mon: str) -> str:
    return f"{weeks.week_title(mon)}発売のガチャ新作"


def month_list_text(ym: str) -> str:
    return f"{ym_label(ym)}発売のガチャ新作"


def maker_month_text(m: str, ym: str) -> str:
    return f"{maker_name(m)} {ym_label(ym)}発売の{maker_cfg(m)['brand']}"


def link_list(links: list[tuple[str, str]]) -> str:
    """[(パス, アンカーテキスト)] → 一覧ページへの導線(パスはサイト内の相対、先頭の / は付ける)。"""
    return '<ul class="links">' + "".join(f'<li><a href="/{esc(p)}">{esc(t)}</a></li>' for p, t in links) + "</ul>"


def month_nav(prev_href: str | None, prev_text: str, next_href: str | None, next_text: str) -> str:
    return ('<div class="weeknav">'
            + (f'<a href="{esc(prev_href)}">← {esc(prev_text)}</a>' if prev_href else "<span></span>")
            + (f'<a href="{esc(next_href)}">{esc(next_text)} →</a>' if next_href else "<span></span>")
            + "</div>")


def group_by_week(pairs: list[tuple[dict, dict]]) -> list[tuple[str, list]]:
    """月のページ用: 週ごとの見出し(週未定・週の記載なしは最後)。"""
    g: dict[str, list] = defaultdict(list)
    for it, e in pairs:
        g[e.get("week") or ("~tbd" if e.get("tbd") else "~none")].append((it, e))
    out = []
    for k in sorted(g):
        rows = sorted(g[k], key=lambda p: (MAKER_ORDER.index(p[0]["maker"]), p[0]["name"]))
        if k == "~tbd":
            title = "週未定（公式「未定」・月のみの予定）"
        elif k == "~none":
            title = "週の記載なし（古い形式の月）"
        else:
            title = f"{weeks.week_title(k)}（{weeks.week_range_label(k)}）"
        out.append((k, title, rows))
    return out


# ---------------------------------------------------------------------------
# 各ページ
# ---------------------------------------------------------------------------

SEARCH_JS = """
<script>
(function () {
  var box = document.getElementById('search-input');
  var mk = document.getElementById('search-maker');
  var pr = document.getElementById('search-price');
  var results = document.getElementById('search-results');
  var status = document.getElementById('search-status');
  if (!box || !results) return;
  var index = null;
  function esc(v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function norm(s) { return String(s || '').normalize('NFKC').toLowerCase(); }
  function run() {
    var q = norm(box.value.trim());
    var m = mk ? mk.value : '';
    var p = pr ? pr.value : '';
    if (!q && !m && !p) { results.innerHTML = ''; status.textContent = ''; return; }
    if (!index) {
      status.textContent = '読み込み中…';
      fetch('/search-index.json').then(function (r) { return r.json(); }).then(function (data) {
        index = data.map(function (it) { it.k = norm(it.n + ' ' + it.c + ' ' + it.w); return it; }); run();
      }).catch(function () { status.textContent = '検索データを読み込めませんでした'; });
      return;
    }
    var words = q ? q.split(/\\s+/) : [];
    var hits = index.filter(function (it) {
      if (m && it.m !== m) return false;
      if (p && it.b !== p) return false;
      return words.every(function (w) { return it.k.indexOf(w) !== -1; });
    });
    status.textContent = hits.length + '件' + (hits.length > 100 ? '（発売の新しい順に100件まで表示）' : '');
    results.innerHTML = hits.slice(0, 100).map(function (it) {
      return '<a class="item" href="/items/' + encodeURIComponent(it.i) + '/"><img class="cap-icon" src="/icons/capsule/' +
        esc(it.b || 'none') + '.svg" alt="" width="48" height="48"><div class="item-body"><div class="meta">' + esc(it.mn) +
        '・' + esc(it.w) + '</div><div class="t">' + esc(it.n) + '</div><div class="price">' + esc(it.p) + '</div></div></a>';
    }).join('');
  }
  box.addEventListener('input', run);
  if (mk) mk.addEventListener('change', run);
  if (pr) pr.addEventListener('change', run);
  var q0 = new URLSearchParams(location.search).get('q');
  if (q0) { box.value = q0; run(); }
})();
</script>
"""


def render_search_box(autofocus: bool = False) -> str:
    return (f'<form class="searchbox" action="/search/" role="search"><input id="search-input" name="q" type="search"'
            f'{" autofocus" if autofocus else ""} placeholder="シリーズ名・JANコード・品番で検索（例: ポケモン、めじるし、Y913563）">'
            '</form>')


def build_search_index(items: list[dict]) -> list[dict]:
    out = []
    for it in sort_items(items):
        b = band_of(it.get("price"))
        out.append({"i": it["id"], "n": it["name"], "m": it["maker"], "mn": maker_name(it["maker"]),
                    "c": " ".join(x for x in (it.get("code"), it.get("jan")) if x), "w": release_short(it),
                    "p": price_text(it) + (f"・{it['types']}" if it.get("types") else ""), "b": b["slug"] if b else ""})
    return out


def render_about_block() -> str:
    paras = "\n".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    return f'<section class="about"><h2>{esc(CONFIG["site_title"])}について</h2>\n{paras}\n<p><a href="/about/">詳しく</a></p></section>'


def new_items(items: list[dict], today: datetime.date, days: int) -> list[dict]:
    """初期取り込み以外で、記録した日が days 日以内のもの(記録した日の新しい順)。"""
    out = []
    for it in items:
        if it.get("initial"):
            continue
        d = datetime.date.fromisoformat(it["first_seen"])
        if 0 <= (today - d).days <= days:
            out.append(it)
    return sorted(out, key=lambda it: (it["first_seen"], sort_key(it)), reverse=True)


def render_top(items: list[dict], today: datetime.date, now: datetime.datetime, wp: dict) -> str:
    this_mon = weeks.monday_of(today).isoformat()
    next_mon = (weeks.monday_of(today) + datetime.timedelta(days=7)).isoformat()
    cur_ym = today.strftime("%Y-%m")
    body = [render_search_box()]
    counts = {m: sum(1 for it in items if it["maker"] == m) for m in MAKER_ORDER}
    body.append(f'<p class="lead">記録 {len(items):,}シリーズ（' + "・".join(f"{maker_name(m)} {counts[m]:,}" for m in MAKER_ORDER)
                + f'）。最終更新: {esc(now.strftime("%Y年%m月%d日 %H:%M"))}</p>')
    for mon, head in ((this_mon, "今週発売"), (next_mon, "来週発売")):
        pairs = wp.get(mon, [])
        body.append(f'<h2>{head}：{esc(weeks.week_title(mon))}（{esc(weeks.week_range_label(mon))}）{len(pairs)}件</h2>')
        body.append(render_grid(pairs) if pairs else '<p class="empty">この週の発売予定は、公式のスケジュールにまだ載っていません（0件）。</p>')
        body.append(f'<p class="more"><a href="/week/{mon}/">{esc(week_list_text(mon))}の一覧（{len(pairs)}件）</a></p>')
    fresh = new_items(items, today, int(CONFIG.get("top_new_days", 7)))[:int(CONFIG.get("top_new_max", 60))]
    body.append(f'<h2>新着（公式スケジュールに新しく載ったもの・{int(CONFIG.get("top_new_days", 7))}日以内）</h2>')
    body.append(render_grid([(it, None) for it in fresh]) if fresh
                else '<p class="empty">この期間に新しく載ったものはありません（0件）。</p>')
    tbd = [(it, e) for it in items for e in live_entries(it) if e.get("tbd") and e["ym"] >= cur_ym]
    if tbd:
        tbd.sort(key=lambda p: (p[1]["ym"], MAKER_ORDER.index(p[0]["maker"]), p[0]["name"]))
        body.append(f'<h2>発売週がまだ決まっていないもの（{len(tbd)}件）</h2>'
                    '<p class="lead">公式の表記が「未定」、または月だけの予定のもの。週が決まると週別の一覧に移ります。</p>')
        body.append(render_table(tbd))
    months = sorted({e["ym"] for it in items for e in it.get("schedule") or []})
    month_links = [(f"archive/{k}/", month_list_text(k)) for k in months if k >= cur_ym][:3]
    maker_links = [(f"maker/{m}/", f"{maker_name(m)}（{maker_cfg(m)['brand']}）の新作") for m in MAKER_ORDER]
    body.append('<h2>一覧から探す</h2>' + link_list(month_links + maker_links))
    body.append('<p class="more"><a href="/week/">週別の一覧</a> ｜ <a href="/archive/">月別</a> ｜ '
                '<a href="/maker/">メーカー別</a> ｜ <a href="/price/">価格帯別</a></p>')
    body.append(render_about_block())
    return page_shell(CONFIG["site_title"], CONFIG["site_description"], "\n".join(body), "", header_ad=True, is_top=True)


def render_week_index(wp: dict, today: datetime.date) -> str:
    this_mon = weeks.monday_of(today).isoformat()
    by_year: dict[str, list] = defaultdict(list)
    for k in sorted(wp, reverse=True):
        by_year[k[:4]].append(k)
    parts = []
    for y in sorted(by_year, reverse=True):
        links = "\n".join(
            f'<a href="/week/{k}/"{" class=\"now\"" if k == this_mon else ""}>{esc(weeks.week_range_label(k))}'
            f'<span class="n">{len(wp[k])}件</span></a>' for k in by_year[y])
        parts.append(f'<h2>{y}年</h2><div class="monthlist">{links}</div>')
    crumbs = [("トップ", ""), ("週別", "week/")]
    keys = sorted(wp)
    span = (f"{len(keys):,}週分（{weeks.week_title(keys[0])}〜{weeks.week_title(keys[-1])}）。" if keys else "")
    return list_page("週別のガチャ新作一覧", "発売週別のガチャ新作一覧", "バンダイとタカラトミーアーツのガチャ新作を、発売週（月曜始まり）ごとにまとめた一覧。",
                     "week/", crumbs, "\n".join(parts),
                     lead=span + "公式の発売週を月曜始まりの週にそろえています（換算の前提は「このサイトについて」）。週の記載が無いもの・未定のものは月別の一覧に出ます。")


def render_week(mon: str, pairs: list, keys: list[str]) -> str:
    title = weeks.week_title(mon)
    rng = weeks.week_range_label(mon)
    i = keys.index(mon)
    prev_k = keys[i - 1] if i > 0 else None
    next_k = keys[i + 1] if i + 1 < len(keys) else None
    nav = ('<div class="weeknav">'
           + (f'<a href="/week/{prev_k}/">← {esc(weeks.week_title(prev_k))}</a>' if prev_k else "<span></span>")
           + (f'<a href="/week/{next_k}/">{esc(weeks.week_title(next_k))} →</a>' if next_k else "<span></span>")
           + "</div>")
    per = {m: sum(1 for it, _ in pairs if it["maker"] == m) for m in MAKER_ORDER}
    labels = sorted({e["label"] for _, e in pairs if e.get("label")})
    lead = ("・".join(f"{maker_name(m)} {per[m]}件" for m in MAKER_ORDER) + "。公式の表記: " + "、".join(labels)
            + "。発売は地域や店舗で前後します。")
    # スマホ幅で表がはみ出して価格・種類数が隠れたため、トップと同じカードにした(2026-12-24)。
    # 表のときに無かった一覧内の広告枠は足さない(広告まわりは明示の依頼があるときだけ変える)。
    # この週が載っている公式の月(月またぎ・2社の表記の違いで2か月になることがある)の一覧へ
    yms = sorted({e["ym"] for _, e in pairs})
    links = [(f"archive/{ym}/", month_list_text(ym)) for ym in yms]
    links += [(f"maker/{m}/{ym}/", maker_month_text(m, ym)) for ym in yms for m in MAKER_ORDER
              if any(it["maker"] == m and e["ym"] == ym for it, e in pairs)]
    body = nav + render_grid(pairs, with_ads=False) + nav + "<h2>この週を含む月の一覧</h2>" + link_list(links)
    crumbs = [("トップ", ""), ("週別", "week/"), (title, f"week/{mon}/")]
    return list_page(f"{title}（{rng}）発売のガチャ新作", f"{title}（{rng}）発売のガチャ新作（{len(pairs)}件）",
                     f"{title}（{rng}）に発売予定のガチャ新作{len(pairs)}件。バンダイ・タカラトミーアーツの税込価格・種類数つき。",
                     f"week/{mon}/", crumbs, body, lead=lead)


def render_archive_index(mp: dict) -> str:
    by_year: dict[str, list] = defaultdict(list)
    for k in sorted(mp, reverse=True):
        by_year[k[:4]].append(k)
    parts = []
    for y in sorted(by_year, reverse=True):
        links = "\n".join(f'<a href="/archive/{k}/">{int(k[5:])}月<span class="n">{len(mp[k])}件</span></a>' for k in by_year[y])
        parts.append(f'<h2>{y}年</h2><div class="monthlist">{links}</div>')
    crumbs = [("トップ", ""), ("月別", "archive/")]
    keys = sorted(mp)
    span = f"{len(keys):,}か月分（{ym_label(keys[0])}〜{ym_label(keys[-1])}）。" if keys else ""
    return list_page("月別のガチャ新作一覧", "発売月別のガチャ新作一覧", "バンダイとタカラトミーアーツのガチャ新作を、公式の発売スケジュールの月ごとにまとめた一覧。",
                     "archive/", crumbs, "\n".join(parts),
                     lead=span + "公式の発売スケジュールの「月」で分けています。1つのシリーズが再入荷などで複数の月に載ることがあります。")


def render_archive_month(ym: str, pairs: list, keys: list[str] | None = None) -> str:
    label = ym_label(ym)
    keys = keys or [ym]
    i = keys.index(ym)
    prev_k = keys[i - 1] if i > 0 else None
    next_k = keys[i + 1] if i + 1 < len(keys) else None
    nav = month_nav(f"/archive/{prev_k}/" if prev_k else None, ym_label(prev_k) if prev_k else "",
                    f"/archive/{next_k}/" if next_k else None, ym_label(next_k) if next_k else "")
    groups = group_by_week(pairs)
    parts = [nav]
    for _, title, rows in groups:
        parts.append(f'<h3 class="sub">{esc(title)}（{len(rows)}件）</h3>' + render_table(rows))
    per = {m: sum(1 for it, _ in pairs if it["maker"] == m) for m in MAKER_ORDER}
    parts.append(nav)
    parts.append("<h2>メーカー別に見る</h2>" + link_list([(f"maker/{m}/{ym}/", maker_month_text(m, ym))
                                                         for m in MAKER_ORDER if per[m]]))
    n_weeks = sum(1 for k, _, _ in groups if not k.startswith("~"))
    lead = ("・".join(f"{maker_name(m)} {per[m]}件" for m in MAKER_ORDER)
            + (f"。{n_weeks}つの発売週に分けています" if n_weeks else "")
            + "。週は当サイトの換算（月曜始まり）で、公式の表記は表の左に出しています。")
    crumbs = [("トップ", ""), ("月別", "archive/"), (label, f"archive/{ym}/")]
    return list_page(f"{label}発売のガチャ新作一覧（バンダイ・タカラトミーアーツ）", f"{label}発売のガチャ新作スケジュール（{len(pairs)}件）",
                     f"{label}に発売予定として公式スケジュールに載ったガチャ{len(pairs)}件（"
                     + "・".join(f"{maker_name(m)} {per[m]}件" for m in MAKER_ORDER) + "）。",
                     f"archive/{ym}/", crumbs, "\n".join(parts), lead=lead)


def render_maker_index(items: list[dict]) -> str:
    parts = []
    for m in MAKER_ORDER:
        mine = [it for it in items if it["maker"] == m]
        yms = sorted({e["ym"] for it in mine for e in it.get("schedule") or []})
        rng = f"{ym_label(yms[0])}〜{ym_label(yms[-1])}" if yms else "なし"
        c = maker_cfg(m)
        parts.append(f'<h2><a href="/maker/{m}/">{esc(c["name"])}（{esc(c["brand"])}）</a></h2>'
                     f'<p class="lead">記録 {len(mine):,}シリーズ（公式スケジュールの{esc(rng)}）。出典: '
                     f'<a href="{esc(safe_http_url(c["source_url"]))}" target="_blank" rel="noopener">{esc(c["source_name"])}</a></p>')
    crumbs = [("トップ", ""), ("メーカー別", "maker/")]
    return list_page("メーカー別のガチャ新作一覧", "メーカー別のガチャ新作一覧", "ガチャ新作をメーカー（バンダイ・タカラトミーアーツ）別にまとめた一覧。",
                     "maker/", crumbs, "\n".join(parts))


def render_maker(m: str, items: list[dict]) -> str:
    c = maker_cfg(m)
    mine = [it for it in items if it["maker"] == m]
    mp = month_pairs(mine)
    by_year: dict[str, list] = defaultdict(list)
    for k in sorted(mp, reverse=True):
        by_year[k[:4]].append(k)
    links = "".join(f'<h3 class="sub">{y}年</h3><div class="monthlist">'
                    + "".join(f'<a href="/maker/{m}/{k}/">{int(k[5:])}月<span class="n">{len(mp[k])}件</span></a>' for k in by_year[y])
                    + "</div>" for y in sorted(by_year, reverse=True))
    latest = sorted(mp)[-3:] if mp else []
    recent = [(it, e) for k in reversed(latest) for it, e in sorted(mp[k], key=lambda p: (p[1].get("week") or "9", p[0]["name"]))]
    body = (links + f'<h2>直近の発売スケジュール（{esc("・".join(ym_label(k) for k in reversed(latest)))}）</h2>'
            + render_table(recent))
    crumbs = [("トップ", ""), ("メーカー別", "maker/"), (c["name"], f"maker/{m}/")]
    return list_page(f"{c['name']}の{c['brand']}新作一覧", f"{c['name']}（{c['brand']}）の新作 {len(mine):,}シリーズ",
                     f"{c['name']}の{c['brand']}の発売スケジュールを月別に。税込価格・種類数・{c['code_label']}つき。",
                     f"maker/{m}/", crumbs, body, lead=f"出典: {c['source_name']}（{c['company']}）。")


def render_maker_month(m: str, ym: str, pairs: list, keys: list[str] | None = None,
                       other_months: dict[str, set[str]] | None = None) -> str:
    c = maker_cfg(m)
    keys = keys or [ym]
    i = keys.index(ym)
    prev_k = keys[i - 1] if i > 0 else None
    next_k = keys[i + 1] if i + 1 < len(keys) else None
    nav = month_nav(f"/maker/{m}/{prev_k}/" if prev_k else None, f"{c['name']} {ym_label(prev_k)}" if prev_k else "",
                    f"/maker/{m}/{next_k}/" if next_k else None, f"{c['name']} {ym_label(next_k)}" if next_k else "")
    groups = group_by_week(pairs)
    parts = [nav]
    for _, title, rows in groups:
        parts.append(f'<h3 class="sub">{esc(title)}（{len(rows)}件）</h3>' + render_table(rows))
    parts.append(nav)
    links = [(f"archive/{ym}/", f"{month_list_text(ym)}（2社まとめて）")]
    links += [(f"maker/{o}/{ym}/", maker_month_text(o, ym)) for o in MAKER_ORDER
              if o != m and ym in (other_months or {}).get(o, set())]
    links.append((f"maker/{m}/", f"{c['name']}（{c['brand']}）の新作一覧"))
    parts.append("<h2>ほかの一覧</h2>" + link_list(links))
    n_weeks = sum(1 for k, _, _ in groups if not k.startswith("~"))
    lead = (f"{c['source_name']}の{ym_label(ym)}に載った{len(pairs)}件"
            + (f"を、{n_weeks}つの発売週に分けています" if n_weeks else "")
            + "。週は当サイトの換算（月曜始まり）で、公式の表記は表の左に出しています。")
    crumbs = [("トップ", ""), ("メーカー別", "maker/"), (c["name"], f"maker/{m}/"), (ym_label(ym), f"maker/{m}/{ym}/")]
    return list_page(f"{c['name']} {ym_label(ym)}発売の{c['brand']}新作一覧",
                     f"{c['name']}（{c['brand']}）{ym_label(ym)}の発売スケジュール（{len(pairs)}件）",
                     f"{c['name']}の{c['brand']}、{ym_label(ym)}発売の{len(pairs)}件。税込価格・種類数つき。",
                     f"maker/{m}/{ym}/", crumbs, "\n".join(parts), lead=lead)


def band_rows(items: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list] = {b["slug"]: [] for b in CONFIG["price_bands"]}
    for it in sort_items(items):
        b = band_of(it.get("price"))
        if b:
            out[b["slug"]].append(it)
    return out


def render_price_index(items: list[dict], br: dict) -> str:
    unknown = sum(1 for it in items if it.get("price") is None)
    links = "\n".join(f'<a href="/price/{b["slug"]}/">{esc(b["label"])}<span class="n">{len(br[b["slug"]]):,}件</span></a>'
                      for b in CONFIG["price_bands"])
    crumbs = [("トップ", ""), ("価格帯別", "price/")]
    return list_page("価格帯別のガチャ新作一覧", "価格帯別のガチャ新作一覧（税込・1回の価格）", "ガチャ新作を1回の税込価格で分けた一覧。",
                     "price/", crumbs, f'<div class="monthlist">{links}</div>',
                     lead=(f"1回の税込価格で分けています。価格をまだ取得していないシリーズ（{unknown:,}件。主にタカラトミーアーツの過去分で、"
                           "価格が詳細ページにしか無いため）は価格帯に振り分けず、週別・月別・検索から探せます。"))


def render_price_band(band: dict, rows: list[dict]) -> str:
    shown = rows[:PRICE_BAND_ROWS_MAX]
    crumbs = [("トップ", ""), ("価格帯別", "price/"), (band["label"], f"price/{band['slug']}/")]
    note = f"（{band['note']}）" if band.get("note") else ""
    body = (render_table([(it, None) for it in shown]) if shown else '<p class="empty">この価格帯のシリーズはまだありません。</p>')
    per = {m: sum(1 for it in rows if it["maker"] == m) for m in MAKER_ORDER}
    lead = ("・".join(f"{maker_name(m)} {per[m]:,}件" for m in MAKER_ORDER) + "。"
            + (f"発売の新しい順。全{len(rows):,}件のうち新しい{len(shown):,}件を表示しています。それより前は月別の一覧からどうぞ。"
               if len(rows) > len(shown) else "発売の新しい順。"))
    others = [(f"price/{b['slug']}/", f"1回{b['label']}のガチャ") for b in CONFIG["price_bands"] if b["slug"] != band["slug"]]
    body += "<h2>ほかの価格帯</h2>" + link_list(others)
    return list_page(f"1回{band['label']}のガチャ新作一覧", f"1回{band['label']}{note}のガチャ新作（{len(rows):,}件）",
                     f"1回の税込価格が{band['label']}のガチャ新作の一覧。バンダイ・タカラトミーアーツ。",
                     f"price/{band['slug']}/", crumbs, body, lead=lead)


def render_item_related(item: dict, e: dict, wp: dict | None, pools: dict | None) -> str:
    """個別ページの下: 同じ週(週が無ければ同じメーカー・同じ月の週未定/週の記載なし)のほかのシリーズと、
    この商品が入っている一覧(週・月・メーカーの月・価格帯・メーカー)への導線。"""
    out = []
    m = item["maker"]
    if e.get("week") and e["week"] in (wp or {}):
        pool = wp[e["week"]]
        head = f"同じ週に発売のシリーズ（{weeks.week_title(e['week'])}）"
        more = (f"week/{e['week']}/", f"{week_list_text(e['week'])} 全{len(pool)}件")
    elif e and not e.get("week"):
        pool = (pools or {}).get((m, e["ym"], bool(e.get("tbd"))), [])
        kind = "週未定" if e.get("tbd") else "週の記載なし"
        head = f"同じ月に載った{maker_name(m)}のシリーズ（{ym_label(e['ym'])}・{kind}）"
        more = (f"maker/{m}/{e['ym']}/", maker_month_text(m, e["ym"]))
    else:
        pool, head, more = [], "", None
    rel = neighbors(pool, item)
    if rel:
        lis = "".join(f'<li><a href="/{item_path(it)}">{esc(it["name"])}</a>'
                      f'<span class="n">{esc(maker_name(it["maker"]))}・{esc(price_text(it))}</span></li>' for it, _ in rel)
        out.append(f'<h2>{esc(head)}</h2><ul class="rel">{lis}</ul>')
        if more and len(pool) - 1 > len(rel):
            out.append(f'<p class="more"><a href="/{esc(more[0])}">{esc(more[1])}を見る</a></p>')
    links = []
    if e.get("week") and e["week"] in (wp or {}):  # 週のページは外れていない掲載がある週だけ作られる
        links.append((f"week/{e['week']}/", week_list_text(e["week"])))
    if e:
        links.append((f"archive/{e['ym']}/", month_list_text(e["ym"])))
        links.append((f"maker/{m}/{e['ym']}/", maker_month_text(m, e["ym"])))
    b = band_of(item.get("price"))
    if b:
        links.append((f"price/{b['slug']}/", f"1回{b['label']}のガチャ新作"))
    links.append((f"maker/{m}/", f"{maker_name(m)}（{maker_cfg(m)['brand']}）の新作一覧"))
    out.append("<h2>このシリーズが載っている一覧</h2>" + link_list(links))
    return '<section class="related">' + "\n".join(out) + "</section>"


def render_item_page(item: dict, wp: dict | None = None, pools: dict | None = None) -> str:
    c = maker_cfg(item["maker"])
    e = primary_entry(item) or {}
    official = safe_http_url(item.get("link"))
    rows = [("メーカー", f"{c['name']}（{c['brand']}）"), ("税込価格", price_text(item) + ("（1回）" if item.get("price") else "")),
            ("発売時期（公式）", entry_text(e) if e else "不明")]
    if item.get("types"):
        rows.append(("種類数", item["types"]))
    if item.get("age"):
        rows.append(("対象年齢", item["age"]))
    if item.get("category"):
        rows.append(("区分（公式）", item["category"]))
    if item.get("jan"):
        rows.append(("JANコード", item["jan"]))
    if item["maker"] == "tta":
        rows.append(("品番", item["code"]))
    elif not item.get("jan"):
        rows.append(("商品コード", item["code"]))
    facts = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in rows)
    if e.get("week"):
        crumbs = [("トップ", ""), ("週別", "week/"), (weeks.week_title(e["week"]), f"week/{e['week']}/"), (item["name"], item_path(item))]
    elif e:
        crumbs = [("トップ", ""), ("月別", "archive/"), (ym_label(e["ym"]), f"archive/{e['ym']}/"), (item["name"], item_path(item))]
    else:
        crumbs = [("トップ", ""), (item["name"], item_path(item))]
    parts = [f'<div class="detail"><h1>{icon_img(item)}<span>{esc(item["name"])}</span></h1>', breadcrumb_nav(crumbs),
             f'<table class="facts">{facts}</table>']
    if e.get("gone_since") and not live_entries(item):
        parts.append(f'<p class="note">{esc(e["gone_since"])}以降、公式の発売スケジュールに見当たりません（延期・中止の可能性）。公式サイトでご確認ください。</p>')
    sched = item.get("schedule") or []
    if len(sched) > 1 or any(x.get("gone_since") or x.get("resale") for x in sched):
        trs = "".join(f'<tr><td class="d">{esc(ym_label(x["ym"]))}</td><td>{esc(entry_text(x))}</td>'
                      f'<td>{"再入荷" if x.get("resale") else ""}{("・" if x.get("resale") and x.get("gone_since") else "")}'
                      f'{esc(x["gone_since"] + "に外れた") if x.get("gone_since") else ""}</td></tr>' for x in sched)
        parts.append('<h2>公式スケジュールへの掲載</h2><div class="tablewrap"><table class="list"><thead><tr><th>月</th>'
                     f'<th>発売時期（公式表記と当サイトの週）</th><th>備考</th></tr></thead><tbody>{trs}</tbody></table></div>')
    notices = item.get("notices") or []
    if notices:
        lis = "".join(f'<li><a href="{esc(safe_http_url(n["url"]))}" target="_blank" rel="noopener">公式の延期のお知らせ</a>'
                      f'（{esc(n["first_seen"])}に確認）</li>' for n in notices if safe_http_url(n.get("url")))
        parts.append(f'<h2>延期のお知らせ</h2><ul class="note">{lis}</ul>')
    hist = item.get("history") or []
    if hist:
        lis = "".join(f"<li>{esc(h['date'])}：{esc('／'.join(h['changes']))}</li>" for h in hist)
        parts.append(f'<h2>記録の更新</h2><ul class="note">{lis}</ul>')
    if official:
        parts.append(f'<a class="official" href="{esc(official)}" target="_blank" rel="noopener">公式サイトで見る（説明・画像・ラインナップ）</a>')
    parts.append('<p class="note">シリーズ名・価格・発売時期・種類数などは公式サイトの掲載から取り出した事実です。説明文と画像は公式サイトでご覧ください。'
                 '発売時期は地域や店舗によって異なります。</p></div>')
    parts.append(render_item_related(item, e, wp, pools))
    desc = (f"{c['name']}の{c['brand']}「{item['name']}」。{release_short(item)}発売予定（公式: {e.get('label') or '週の記載なし'}）。"
            f"{price_text(item)}" + (f"・{item['types']}" if item.get("types") else "") + "。")
    return page_shell(f"{item['name']}（{c['name']}・{release_short(item)}）", desc[:160], "\n".join(parts),
                      item_path(item), extra_head=breadcrumb_ld(crumbs), header_ad=True)


def render_search_page() -> str:
    makers = "".join(f'<option value="{m}">{esc(maker_name(m))}</option>' for m in MAKER_ORDER)
    bands = "".join(f'<option value="{b["slug"]}">{esc(b["label"])}</option>' for b in CONFIG["price_bands"])
    body = (render_search_box(autofocus=True)
            + f'<div class="filters"><label>メーカー <select id="search-maker"><option value="">すべて</option>{makers}</select></label>'
            + f'<label>価格 <select id="search-price"><option value="">すべて</option>{bands}</select></label></div>'
            + '<p id="search-status"></p><div class="grid" id="search-results"></div>'
            + '<p class="lead">シリーズ名・JANコード・品番（一部でも可）で探せます。スペースで区切ると、すべてを含むものに絞ります。メーカーと価格でも絞り込めます。</p>'
            + SEARCH_JS)
    crumbs = [("トップ", ""), ("検索", "search/")]
    return list_page("検索", "検索", "ガチャ新作を、シリーズ名・JANコード・品番・メーカー・価格で検索。", "search/", crumbs, body)


def data_ranges(items: list[dict]) -> dict[str, tuple[str, str, int]]:
    out = {}
    for m in MAKER_ORDER:
        yms = sorted({e["ym"] for it in items if it["maker"] == m for e in it.get("schedule") or []})
        out[m] = (yms[0], yms[-1], sum(1 for it in items if it["maker"] == m)) if yms else ("", "", 0)
    return out


def render_about_page(items: list[dict]) -> str:
    paras = "".join(f"<p>{esc(x)}</p>" for x in CONFIG.get("about") or [])
    src = "".join(f'<li>{esc(maker_cfg(m)["name"])}：<a href="{esc(safe_http_url(maker_cfg(m)["source_url"]))}" target="_blank" '
                  f'rel="noopener">{esc(maker_cfg(m)["source_name"])}</a>（{esc(maker_cfg(m)["company"])}）</li>' for m in MAKER_ORDER)
    rng = data_ranges(items)
    rec = "".join(f"<li>{esc(maker_name(m))}：{n:,}シリーズ（公式スケジュールの{esc(ym_label(a))}〜{esc(ym_label(b))}）</li>"
                  for m, (a, b, n) in rng.items() if n)
    no_price = sum(1 for it in items if it.get("price") is None)
    extra = (
        f"<h2>出典</h2><ul>{src}</ul>"
        "<p>毎朝1回、2社の発売スケジュール（当月・翌月、月の後半は翌々月も）を確認し、新しく載ったシリーズだけ詳細ページから価格・種類数などを取り出しています。</p>"
        f"<h2>記録している範囲</h2><ul>{rec}</ul>"
        f"<p>過去分は公式スケジュールの一覧から取り込みました。一覧に価格が無いタカラトミーアーツの過去分などは、価格・種類数を取得していないものがあります（価格未取得 {no_price:,}件）。</p>"
        "<h2>発売週のそろえ方</h2>"
        "<p>2社とも発売時期は「週」単位で、日付は出ていません。当サイトでは月曜始まりの週にそろえて並べ、公式の表記もそのまま併記しています。</p>"
        "<ul><li>タカラトミーアーツ「12月21日週発売」：表記の日付の週（月曜始まり）としています。公式の注記では「出荷予定日の3日目以降の週で表記」とされています。</li>"
        f"<li>バンダイ「12月第3週より順次」：「第◯週」の数え方は公式に説明が見当たらないため、当サイトでは<strong>{esc(weeks.BANDAI_RULE)}</strong>として換算しています。"
        "過去の発売スケジュールの並び（1日が水曜日の月に「第5週」があり、1日が日曜日の月には「第5週」が無いこと）と矛盾しない数え方ですが、"
        "公式に確認したものではありません。実際とは1週ずれている可能性があります。また、日曜始まりの週を月曜始まりにそろえるため、1日ずれます。</li>"
        "<li>「未定」や、月だけの予定（「1月発売予定」など）は週を決めず、月別の一覧とトップの「発売週がまだ決まっていないもの」に出します。</li></ul>"
        "<h2>延期・変更の扱い</h2>"
        "<p>公式のスケジュールで発売週が変わったときや、スケジュールから外れたときは、各シリーズのページの「記録の更新」に日付つきで残します。"
        "タカラトミーアーツの「発売日延期のお知らせ」は、シリーズ名が一致したものにリンクを付けています。延期後の時期は、公式のスケジュールに載り直した時点で反映されます。</p>"
        f"<h2>非公式サイトです</h2><p>当サイトは{esc(companies_text())}とは関係のない非公式サイトです。掲載内容についてのお問い合わせを公式サイトへなさらないようお願いします。"
        "公式の説明文と商品画像は載せていません。アイコン（カプセルの絵）は当サイトが用意したもので、色は価格帯の目安です。</p>"
    )
    crumbs = [("トップ", ""), ("このサイトについて", "about/")]
    return list_page("このサイトについて", "このサイトについて", "ガチャポチについて。出典・発売週のそろえ方・非公式である旨。",
                     "about/", crumbs, f'<div class="about-body">{paras}{extra}</div>')


def generate_robots() -> str:
    lines = [f"User-agent: {bot}" for bot in AI_TRAINING_BOTS]
    lines += ["Disallow: /", "", "User-agent: *", "Allow: /", "", f"Sitemap: {site_url()}sitemap.xml", ""]
    return "\n".join(lines)


def generate_sitemap(items: list[dict], wp: dict, mp: dict, br: dict) -> str:
    base = site_url()
    latest = max((lastmod(it) for it in items), default=None) or None
    urls = [(base, latest), (base + "week/", latest), (base + "archive/", latest), (base + "maker/", latest),
            (base + "price/", latest), (base + "search/", None), (base + "about/", None)]
    for k in sorted(wp, reverse=True):
        urls.append((f"{base}week/{k}/", max(lastmod(it) for it, _ in wp[k]) or None))
    for k in sorted(mp, reverse=True):
        urls.append((f"{base}archive/{k}/", max(lastmod(it) for it, _ in mp[k]) or None))
    for m in MAKER_ORDER:
        mine = [it for it in items if it["maker"] == m]
        urls.append((f"{base}maker/{m}/", max((lastmod(it) for it in mine), default=None) or None))
        for k in sorted({e["ym"] for it in mine for e in it.get("schedule") or []}, reverse=True):
            urls.append((f"{base}maker/{m}/{k}/", max(lastmod(it) for it in mine if any(e["ym"] == k for e in it["schedule"])) or None))
    for b in CONFIG["price_bands"]:
        urls.append((f"{base}price/{b['slug']}/", max((lastmod(it) for it in br[b["slug"]]), default=None) or None))
    for it in sort_items(items):
        urls.append((base + item_path(it), lastmod(it) or None))
    body = "\n".join(f"<url><loc>{esc(u)}</loc>" + (f"<lastmod>{d}</lastmod>" if d else "") + "</url>" for u, d in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}\n</urlset>\n'


def generate_feed(items: list[dict], today: datetime.date, now: datetime.datetime) -> dict:
    """ポチフル連携用の feed.json(ポチフルの feed 仕様 v1)。公式スケジュールに新しく載った日(first_seen)が
    直近 feed_days 日以内のシリーズを新しい順に最大 feed_max_items 件。初期取り込み分は入れない。
    画像は無し(公式画像は使わない)。icon に当サイトのカプセルのアイコン、brand にメーカー名。"""
    out = []
    for it in new_items(items, today, int(CONFIG.get("feed_days", 3))):
        note = f"{release_short(it)}発売・{price_text(it)}" + (f"・{it['types']}" if it.get("types") else "")
        out.append({"id": f"gacha:{it['id']}", "title": it["name"], "url": site_url() + item_path(it),
                    "date": it["first_seen"], "note": note, "brand": maker_name(it["maker"]), "source": "gacha",
                    "source_name": CONFIG["site_title"], "icon": f"{site_url()}icons/capsule/{icon_of(it)}.svg"})
    return {"version": 1, "site": "gacha", "site_name": CONFIG["site_title"], "site_url": site_url(),
            "generated": now.isoformat(timespec="seconds"), "items": out[:int(CONFIG.get("feed_max_items", 20))]}


# ---------------------------------------------------------------------------
# 書き出し
# ---------------------------------------------------------------------------

def write(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    atomic_write_text(path, text)


def clean_stale(base: Path, valid: set[str]) -> int:
    n = 0
    if base.is_dir():
        for d in base.iterdir():
            if d.is_dir() and d.name not in valid:
                shutil.rmtree(d)
                n += 1
    return n


def generate(data_dir: Path, docs_dir: Path, today: datetime.date, now: datetime.datetime | None = None) -> dict:
    global DOCS
    DOCS = Path(docs_dir)
    now = now or datetime.datetime.now(JST)
    items = load_all(Path(data_dir))
    DOCS.mkdir(parents=True, exist_ok=True)
    wp = week_pairs(items)
    mp = month_pairs(items)
    br = band_rows(items)
    week_keys = sorted(wp)

    write(DOCS / "index.html", render_top(items, today, now, wp))
    write(DOCS / "week" / "index.html", render_week_index(wp, today))
    for k in week_keys:
        write(DOCS / "week" / k / "index.html", render_week(k, wp[k], week_keys))
    write(DOCS / "archive" / "index.html", render_archive_index(mp))
    month_keys = sorted(mp)
    for k, pairs in mp.items():
        write(DOCS / "archive" / k / "index.html", render_archive_month(k, pairs, month_keys))
    write(DOCS / "maker" / "index.html", render_maker_index(items))
    maker_mp = {m: month_pairs([it for it in items if it["maker"] == m]) for m in MAKER_ORDER}
    maker_months: dict[str, set[str]] = {m: set(maker_mp[m]) for m in MAKER_ORDER}
    for m in MAKER_ORDER:
        write(DOCS / "maker" / m / "index.html", render_maker(m, items))
        mkeys = sorted(maker_mp[m])
        for k, pairs in maker_mp[m].items():
            write(DOCS / "maker" / m / k / "index.html", render_maker_month(m, k, pairs, mkeys, maker_months))
    write(DOCS / "price" / "index.html", render_price_index(items, br))
    for b in CONFIG["price_bands"]:
        write(DOCS / "price" / b["slug"] / "index.html", render_price_band(b, br[b["slug"]]))
    pools = unweek_pools(items)
    for it in items:
        write(DOCS / item_path(it) / "index.html", render_item_page(it, wp, pools))
    write(DOCS / "search" / "index.html", render_search_page())
    write(DOCS / "about" / "index.html", render_about_page(items))

    # データから消えたページを片付ける(通常は起きない)
    stale = clean_stale(DOCS / "items", {it["id"] for it in items})
    stale += clean_stale(DOCS / "week", set(week_keys))
    stale += clean_stale(DOCS / "archive", set(mp))
    for m in MAKER_ORDER:
        stale += clean_stale(DOCS / "maker" / m, maker_months[m])

    icons_out = DOCS / "icons" / "capsule"
    icons_out.mkdir(parents=True, exist_ok=True)
    for f in ICON_SRC.glob("*.svg"):
        target = icons_out / f.name
        if not target.exists() or target.read_bytes() != f.read_bytes():
            shutil.copyfile(f, target)

    # CSSは1ファイルにまとめる(約7,000ページに埋め込むと生成物が数十MB増えるため。100均ポチはページ埋め込み)
    write(DOCS / "style.css", build_css().lstrip())
    write(DOCS / "search-index.json", json.dumps(build_search_index(items), ensure_ascii=False, separators=(",", ":")))
    write(DOCS / "sitemap.xml", generate_sitemap(items, wp, mp, br))
    write(DOCS / "robots.txt", generate_robots())
    write(DOCS / "feed.json", json.dumps(generate_feed(items, today, now), ensure_ascii=False, indent=1) + "\n")
    write(DOCS / "CNAME", site_url().replace("https://", "").strip("/") + "\n")
    write(DOCS / ".nojekyll", "")
    return {"items": len(items), "weeks": len(wp), "months": len(mp), "stale_removed": stale}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ガチャポチの静的サイト生成")
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--docs-dir", default=str(ROOT / "docs"))
    ap.add_argument("--today", help="今日の日付(YYYY-MM-DD。テスト・ローカル確認用)")
    args = ap.parse_args(argv)
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.datetime.now(JST).date()
    r = generate(Path(args.data_dir), Path(args.docs_dir), today)
    print(f"generated: {r['items']} item pages, {r['weeks']} week pages, {r['months']} month pages, maker/price/search/about, "
          "sitemap.xml, search-index.json, feed.json" + (f" / removed {r['stale_removed']} stale pages" if r["stale_removed"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
