"""タカラトミーアーツ「ガチャ」公式サイトの発売カレンダー・商品詳細・おしらせのパーサー。

一覧 https://www.takaratomy-arts.co.jp/items/gacha/calendar/?ym=YYYYMM
  <p class="year_month black">2026.12</p> のあとに <div class="group ..."> が並ぶ。近年は各グループに
  <h3>12月21日週発売</h3> の見出しがある。古い月(例 2020年1月)は見出しが無く、週は分からない。
  商品は <a href="../../item.html?n=<品番>"> と <p class="black">商品名</p>。画像URLは取らない。
詳細 https://www.takaratomy-arts.co.jp/items/item.html?n=<品番>
  「■価格:300円(税込) ■発売時期:2026年12月（12月21日週発売）」の行、商品名(h2)、種類数(本文の「全5種」)、
  アンケートリンクの JAN(チェックデジットが合うときだけ)を取る。本文の説明文そのものは返さない。
おしらせ https://www.takaratomy-arts.co.jp/items/gacha/
  「おしらせ」欄の「〜発売日延期のお知らせ」のリンクを取る(商品との突き合わせは crawl.py)。
"""

from __future__ import annotations

import re
import unicodedata

from htmltext import jan_ok, text_of, types_of, yen

BASE = "https://www.takaratomy-arts.co.jp"
NOTICE_PAGE = f"{BASE}/items/gacha/"


def list_url(ym: str) -> str:
    return f"{BASE}/items/gacha/calendar/?ym={ym.replace('-', '')}"


def detail_url(code: str) -> str:
    return f"{BASE}/items/item.html?n={code}"


class ParseError(Exception):
    pass


_PAGE_MONTH = re.compile(r'year_month black">\s*(\d{4})\.(\d{1,2})\s*<')
_GROUP_SPLIT = re.compile(r'<div class="group[^"]*">')
_ITEM = re.compile(r'<a href="[^"]*item\.html\?n=([A-Za-z0-9_-]+)"[^>]*>(.*?)</a>', re.S)


def parse_list(html: str) -> dict:
    """カレンダー → {"ym", "groups": [{"label": "12月21日週発売" | None, "items": [{"code","name"}]}], "cards"}。"""
    m = _PAGE_MONTH.search(html)
    if not m:
        raise ParseError("ページの年月が見つかりません")
    ym = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    body = html[m.end():]
    # 一覧の終わり(注記の ul か検索欄)までに限る。おすすめ等の別枠の商品リンクを拾わないため
    end = min([i for i in (body.find('<ul class="semibold">'), body.find('id="gachasearch"')) if i >= 0] or [len(body)])
    body = body[:end]
    groups = []
    for chunk in _GROUP_SPLIT.split(body)[1:]:
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", chunk, re.S)
        items = []
        for code, inner in _ITEM.findall(chunk):
            name_m = re.search(r'<p class="black">(.*?)</p>', inner, re.S)
            items.append({"code": code, "name": text_of(name_m.group(1)) if name_m else ""})
        groups.append({"label": text_of(h3.group(1)) if h3 else None, "items": items})
    cards = sum(len(g["items"]) for g in groups)
    return {"ym": ym, "groups": groups, "cards": cards}


_HEAD_LINE = re.compile(r"■\s*価格\s*[:：]\s*([^■<]*)")
_RELEASE = re.compile(r"■\s*発売時期\s*[:：]\s*([^■<]*)")
_JAN_LINK = re.compile(r"[?&]q\d+=(\d{13})\b")


def parse_detail(html: str) -> dict:
    """詳細 → {"name","price","price_text","release_text","types","types_count","jan"}。説明文は返さない。"""
    sec_i = html.find('<section id="detail">')
    if sec_i < 0:
        raise ParseError("商品詳細の欄が見つかりません")
    sec = html[sec_i:]
    sec_end = sec.find("</section>")
    sec = sec[:sec_end] if sec_end > 0 else sec
    name_m = re.search(r"<h2>(.*?)</h2>", sec, re.S)
    price_m = _HEAD_LINE.search(sec)
    rel_m = _RELEASE.search(sec)
    summary_m = re.search(r'<div class="summary">(.*?)</div>', sec, re.S)
    types_text, types_count = types_of(text_of(summary_m.group(1), br="") if summary_m else "")
    price_text = unicodedata.normalize("NFKC", text_of(price_m.group(1))) if price_m else None
    jan = None
    for cand in _JAN_LINK.findall(sec):
        if jan_ok(cand):
            jan = cand
            break
    return {
        "name": text_of(name_m.group(1)) if name_m else None,
        "price": yen(price_text) if price_text and "税込" in price_text else None,
        "price_text": price_text,
        "release_text": text_of(rel_m.group(1)) if rel_m else None,
        "types": types_text,
        "types_count": types_count,
        "jan": jan,
    }


_NOTICE = re.compile(r'<a href="([^"]+)"[^>]*>([^<]*延期[^<]*)</a>')
_QUOTED = re.compile(r"「(.+?)」")


def parse_notices(html: str) -> list[dict]:
    """「おしらせ」欄の延期のお知らせ → [{"title","url","names"}]。コメントアウトされた古い告知は除く。"""
    live = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    i = live.find('<div id="news">')
    if i < 0:
        return []
    out = []
    for href, title in _NOTICE.findall(live[i:i + 20000]):
        url = href if href.startswith("http") else BASE + (href if href.startswith("/") else "/" + href)
        t = text_of(title)
        out.append({"title": t, "url": url, "names": _QUOTED.findall(t)})
    return out
