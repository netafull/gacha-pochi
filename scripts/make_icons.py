#!/usr/bin/env python3
"""価格帯ごとのカプセルのアイコン(ドット絵SVG、32×32)を作る。当サイトのオリジナル素材(公式画像は使わない)。

16×16 のドット絵を2倍にして、姉妹サイトと同じ 32マスの viewBox・crispEdges で書き出す。
色は価格帯(config.json の price_bands の slug)ごと。価格が分からない商品は灰色の none。
直したら `python3 scripts/make_icons.py` で static/icons/capsule/ を作り直す(生成時に docs/ へ写される)。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "icons" / "capsule"

# 上半分(色つきのふた)を c、下半分(透明なカップ)を w、輪郭 k、光沢 h、影 s
CAPSULE = """
................
.....kkkkkk.....
...kkcccccckk...
..kcchhcccccck..
..kchhccccccck..
.kcchccccccccck.
.kcccccccccccck.
.kkkkkkkkkkkkkk.
.kwwwwwwwwwwwsk.
.kwwwwwwwwwwwsk.
..kwwwwwwwwwsk..
..kwwwwwwwwssk..
...kkwwwwsskk...
.....kkkkkk.....
................
................
"""

COLORS = {
    "200": "#5DAA5A",
    "300": "#4F8BD6",
    "400": "#E25B5B",
    "500": "#9A7BD1",
    "600": "#F0B429",
    "none": "#A0A6AC",
}
BASE = {"k": "#3E3A39", "w": "#F4F7F9", "h": "#FFFFFF", "s": "#C9CDD2"}


def svg(color: str) -> str:
    pal = dict(BASE, c=color)
    rects = []
    for y, row in enumerate(CAPSULE.strip("\n").split("\n")):
        for x, ch in enumerate(row):
            if ch in pal:
                rects.append(f'<rect x="{x * 2}" y="{y * 2}" width="2" height="2" fill="{pal[ch]}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32" '
            f'shape-rendering="crispEdges">{"".join(rects)}</svg>\n')


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for slug, color in COLORS.items():
        (OUT / f"{slug}.svg").write_text(svg(color), encoding="utf-8")
    print(f"wrote {len(COLORS)} icons to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
