"""テスト用の合成HTML(公式ページの構造だけをまねたもの)。説明文の代わりに DESCMARKER を入れ、
これがデータや生成物に出てこないことを確かめる。実在の商品の説明文・画像は入れない。"""

from __future__ import annotations

DESC = "DESCMARKER説明文"


def bandai_card(jan13: str, name: str, price: str = "300", cat=("station", "ガシャポン"), resale: bool = False) -> str:
    rs = '<div class="c-card__resale"><span class="c-card__resale--txt">再入荷</span></div>' if resale else ""
    return (f'<div class="c-card__list c-card__row --col4"><a class="c-card__link" href="../products/detail.php?jan_code={jan13}000" '
            f'alt="{name}"><p class="c-card__thumb --squre"><img loading="lazy" src="https://example.invalid/x.jpg" alt=""></p>'
            f'<p class="c-card__name">{name}</p><div class="c-card__bottom"><i class="c-card__category --{cat[0]}" '
            f'data-category="{cat[0]}">{cat[1]}</i><p class="c-card__price"><span class="c-card__price--main">{price}</span>'
            f'<span class="c-card__price--sub">円</span></p></div>{rs}</a></div>')


def bandai_week(label_html: str, cards: list[str]) -> str:
    return (f'<div class="week"><div class="pg-tit__week">{label_html}　<br class="is-sponly"><small class="pg-schedule__notice">'
            f'※発売時期は地域や店舗によって異なる場合があります。</small></div><div class="pg-schedule__lists c-card__rows c-inner">'
            + "".join(cards) + "</div></div>")


def bandai_nth(month: int, n: int) -> str:
    return (f'<span class="pg-schedule__month--date">{month}</span><span class="pg-schedule__month--text">月第</span>'
            f'<span class="pg-schedule__month--date">{n}</span><span class="pg-schedule__month--text">週より順次</span>')


BANDAI_TBD = '<span class="pg-schedule__month--tbd">未定</span>'


def bandai_list(ym: str, weeks: list[str]) -> str:
    y, m = ym.split("-")
    nav = '<a class="p-gnav__contentLink c-card__link" href="https://gashapon.jp/x/"><p>ナビ</p></a>'
    return (f'<html><body><header>{nav}</header><h2 class="pg-tit__main"><span class="pg-tit__main--mo">{y}.{int(m)}</span>'
            f'<span class="pg-tit__main--page">発売スケジュール</span></h2><div class="pg-data__schedule">'
            + "".join(weeks) + "</div></body></html>")


def bandai_detail(name: str, release: str = "2026年12月 第1週", price: str = "300円", types: str = "全6種",
                  age: str = "15才以上") -> str:
    def dl(t, d):
        return (f'<dl class="pg-detailDefinition"><dt class="pg-detailDefinition__title">{t}</dt>'
                f'<dd class="pg-detailDefinition__detail">{d}</dd></dl>')
    return (f'<html><head><meta name="Description" content="{DESC}"><meta property="og:title" content="{name}">'
            f'<meta property="og:description" content="{DESC}"></head><body><p>{DESC}</p>'
            '<div class="pg-detailDefinition__wrap"><dl class="pg-detailDefinition"><dt class="pg-detailDefinition__title">発売時期</dt>'
            f'<dd class="pg-detailDefinition__detail --releaseDate"> {release} <br /> </dd></dl>'
            + dl(" 価格(税込) ", price) + dl("種類数", types) + dl("対象年齢", f" {age} ") + "</div></body></html>")


def tta_group(label: str | None, items: list[tuple[str, str]]) -> str:
    h3 = ""
    if label:
        h3 = f"<h3 class=\"black\">{label}</h3>"
    links = "".join(f'<a href="../../item.html?n={c}"><div class="img"><img src="https://example.invalid/{c}_b.jpg" alt=""></div>'
                    f'<p class="black">{n}</p></a>' for c, n in items)
    return f'<div class="group{" isSet" if label else ""}">{h3}<div class="itemWrap">{links}</div></div>'


def tta_label(month: int, day: int) -> str:
    return f"<em>{month}</em>月<em>{day}</em>日週発売"


def tta_list(ym: str, groups: list[str]) -> str:
    y, m = ym.split("-")
    return (f'<html><body><select><option value="202612">2026年12月</option></select><p class="year_month black">{y}.{int(m)}</p>'
            + "".join(groups)
            + '<ul class="semibold"><li>※出荷予定日の3日目以降の週で表記しています。</li></ul>'
            '<div id="gachasearch"><a href="../../item.html?n=Y000001"><p class="black">別枠のおすすめ</p></a></div></body></html>')


def tta_detail(name: str, price: str = "300円(税込)", release: str = "2026年12月（12月21日週発売）", types: str = "全5種",
               jan: str = "4904790913563") -> str:
    return (f'<html><head><meta name="description" content="{DESC}"></head><body><section id="detail"><div class="head">'
            f'<h3>{DESC}キャッチ</h3><h2>{name}</h2><p>■価格:{price} ■発売時期:{release}</p></div>'
            f'<div class="summary"><p>{DESC}。ラインナップは<br />「A」<br />「B」の{types}。</p></div>'
            f'<a id="btn_survey" href="https://www.takaratomyfans.com/gacha/?q253532={jan}">アンケート</a></section></body></html>')


def tta_notices(items: list[tuple[str, str]], commented: list[tuple[str, str]] = ()) -> str:
    live = "".join(f'<p> <a href="{u}">「{n}」発売日延期のお知らせ</a> </p>' for n, u in items)
    old = "".join(f'<!-- <dl><dd><p><a href="{u}">「{n}」発売日延期のお知らせ</a></p></dd></dl> -->' for n, u in commented)
    return (f'<html><body><div id="news"><dl><dt class="semibold">おしらせ</dt><dd>{live}</dd></dl>{old}'
            '<dl><dt>2026.12.20</dt><dd><p><a href="calendar/?ym=202612">カレンダーを更新しました</a></p></dd></dl></div></body></html>')
