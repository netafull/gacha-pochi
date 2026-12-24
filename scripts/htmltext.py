"""HTML断片を平文にする小さな共通関数(パーサー2本で共有)。"""

from __future__ import annotations

import html
import re
import unicodedata

_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.I)
_WS = re.compile(r"[ \t\r\n　]+")


def text_of(fragment: str, br: str = " ") -> str:
    """タグを落として実体参照を戻し、空白を1つにまとめる。"""
    s = _BR.sub(br, fragment or "")
    s = html.unescape(_TAG.sub("", s))
    return _WS.sub(" ", s).strip()


def yen(s: str | None) -> int | None:
    """「1,000」「300円」→ 整数。読めなければ None。"""
    if not s:
        return None
    m = re.search(r"\d[\d,]*", unicodedata.normalize("NFKC", s))
    if not m:
        return None
    try:
        return int(m.group(0).replace(",", ""))
    except ValueError:
        return None


TYPES_RE = re.compile(r"全\s*(\d+)\s*種(?:類)?(?:\s*[＋+]\s*(?:シークレット|シ－クレット)\s*(?:\d+\s*種(?:類)?)?)?")


def types_of(text: str) -> tuple[str | None, int | None]:
    """「全6種」「全5種＋シークレット1種」を取り出す(最初の1つ)。戻り値は(表記, 種類数)。"""
    if not text:
        return None, None
    t = unicodedata.normalize("NFKC", text)
    m = TYPES_RE.search(t)
    if not m:
        return None, None
    return _WS.sub("", m.group(0)), int(m.group(1))


def jan_ok(code: str) -> bool:
    """JAN(13桁)のチェックデジットが合うか。"""
    if not re.fullmatch(r"\d{13}", code or ""):
        return False
    d = [int(c) for c in code]
    s = sum(d[i] * (3 if i % 2 else 1) for i in range(12))
    return (10 - s % 10) % 10 == d[12]
