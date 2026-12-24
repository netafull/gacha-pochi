"""バンダイ「ガシャポン」公式サイト(gashapon.jp)の発売スケジュール一覧と商品詳細のパーサー。

一覧 https://gashapon.jp/schedule/?ym=YYYYMM
  <div class="week"> ごとに見出し <div class="pg-tit__week">(「12月第3週より順次」または「未定」)と、
  商品カード <a class="c-card__link" href="../products/detail.php?jan_code=<JAN13桁+000>"> が並ぶ。
  カードから取るのは: jan_code・商品名(c-card__name)・価格(c-card__price--main。詳細ページの表記は「価格(税込)」)・
  区分(data-category と表示名)・「再入荷」の印。画像URLは取らない。
詳細 https://gashapon.jp/products/detail.php?jan_code=...
  <dt class="pg-detailDefinition__title">発売時期／価格(税込)／種類数／対象年齢</dt><dd>…</dd> を取る。
  説明文(meta description・本文)は取らない。
"""

from __future__ import annotations

import re

from htmltext import jan_ok, text_of, types_of, yen

BASE = "https://gashapon.jp"


def list_url(ym: str) -> str:
    """ym は 'YYYY-MM'。"""
    return f"{BASE}/schedule/?ym={ym.replace('-', '')}"


def detail_url(jan_code: str) -> str:
    return f"{BASE}/products/detail.php?jan_code={jan_code}"


def code_of(jan_code: str) -> str:
    """URLの jan_code(JAN13桁に「000」を足した16桁)から、サイト内IDに使う13桁を取り出す。形が違えばそのまま。"""
    if re.fullmatch(r"\d{13}000", jan_code):
        return jan_code[:13]
    return jan_code


class ParseError(Exception):
    pass


_PAGE_MONTH = re.compile(r'pg-tit__main--mo">\s*(\d{4})\.(\d{1,2})\s*<')
_WEEK_SPLIT = re.compile(r'<div class="pg-tit__week">')
_CARD = re.compile(r'<a class="c-card__link" href="[^"]*detail\.php\?jan_code=(\d+)"[^>]*>(.*?)</a>', re.S)


def parse_list(html: str) -> dict:
    """一覧ページ → {"ym": "YYYY-MM", "groups": [{"label", "items": [...]}], "cards": 総カード数}。
    ページ自体の月が読めないときは ParseError(指定と違う月が返ってきたことを検出するため)。"""
    m = _PAGE_MONTH.search(html)
    if not m:
        raise ParseError("ページの年月が見つかりません")
    ym = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    groups = []
    for chunk in _WEEK_SPLIT.split(html)[1:]:
        head_html, _, rest = chunk.partition("</div>")
        label = text_of(head_html).split("※")[0].strip()
        items = []
        for jan_code, inner in _CARD.findall(rest.split('<div class="pg-tit__week">')[0]):
            name_m = re.search(r'<p class="c-card__name">(.*?)</p>', inner, re.S)
            cat_m = re.search(r'data-category="(\w+)"[^>]*>(.*?)</i>', inner, re.S)
            price_m = re.search(r'c-card__price--main">(.*?)</span>', inner, re.S)
            items.append({
                "jan_code": jan_code,
                "code": code_of(jan_code),
                "name": text_of(name_m.group(1)) if name_m else "",
                "price": yen(text_of(price_m.group(1))) if price_m else None,
                "category_key": cat_m.group(1) if cat_m else "",
                "category": text_of(cat_m.group(2)) if cat_m else "",
                "resale": "c-card__resale" in inner,
                "jan_valid": jan_ok(code_of(jan_code)),
            })
        groups.append({"label": label, "items": items})
    cards = len(_CARD.findall(html))
    return {"ym": ym, "groups": groups, "cards": cards}


_DL = re.compile(r'<dt class="pg-detailDefinition__title">(.*?)</dt>\s*<dd class="pg-detailDefinition__detail[^"]*">(.*?)</dd>',
                 re.S)


def parse_detail(html: str) -> dict:
    """詳細ページ → 事実だけ(発売時期の表記・税込価格・種類数・対象年齢・商品名)。説明文は返さない。"""
    facts: dict[str, str] = {}
    for dt, dd in _DL.findall(html):
        facts[text_of(dt)] = text_of(dd)
    if not facts:
        raise ParseError("商品情報の欄(dt/dd)が見つかりません")
    name_m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
    types_text, types_count = types_of(facts.get("種類数", ""))
    price_key = next((k for k in facts if k.startswith("価格")), None)
    return {
        "name": text_of(name_m.group(1)) if name_m else None,
        "release_text": facts.get("発売時期") or None,
        "price": yen(facts.get(price_key)) if price_key else None,
        "price_label": price_key,
        "types": types_text or (facts.get("種類数") or None),
        "types_count": types_count,
        "age": facts.get("対象年齢") or None,
    }
