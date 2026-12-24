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

# 縦長のカプセル。上半分が色つきのふた c(右側の影 d)、下半分が色の薄い透明カップ l で、中に景品 p が見える。
# ふたとカップの境目はふたの色を暗くした d の線(黒い横帯にしない)。輪郭 k、光沢 h、カップの反射 w・影 s。
# 2026-12-24: 旧デザイン(横長の丸・黒い横帯・白い下半分)が400円の赤でモンスターボールに似ていたため、
# 縦長・帯は同系色・下半分も色つきに変えた。黒い横帯・白い下半分・中央のボタン状の丸は使わないこと。
CAPSULE = """
................
......kkkk......
....kkcccckk....
...kcchhcccdk...
...kchhccccdk...
...kchcccccdk...
...kcccccccdk...
...kddddddddk...
...kwlllllllk...
...kwllpplllk...
...kwlppppllk...
...kwlppppllk...
...klllppllsk...
....kklllsskk...
......kkkk......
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
BASE = {"k": "#3E3A39", "h": "#FFFFFF", "w": "#FFFFFF"}


def mix(color: str, target: str, ratio: float) -> str:
    """color を target へ ratio の割合で寄せた色。"""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(target[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(x * (1 - ratio) + y * ratio) for x, y in zip(a, b))


def palette(color: str) -> dict:
    return dict(BASE, c=color, d=mix(color, "#000000", 0.28), l=mix(color, "#FFFFFF", 0.80),
                s=mix(color, "#FFFFFF", 0.55), p=mix(color, "#FFFFFF", 0.35))


def svg(color: str) -> str:
    pal = palette(color)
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
