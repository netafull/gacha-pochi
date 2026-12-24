"""2社の「発売週」の表記を、月曜始まりの週(その週の月曜の日付)にそろえる。

- タカラトミーアーツ「12月21日週発売」: 見出しの日付がそのまま週の初日(実データでは月曜)。月曜でなければ
  その日を含む週の月曜に寄せ、ずれたことを返す。公式の注記は「出荷予定日の3日目以降の週で表記」。
- バンダイ「12月第3週より順次」: 「第◯週」の起点は公式に定義が見当たらない(未確認)。当サイトは
  「その月の1日を含む週(日曜始まりのカレンダーの行)を第1週」とみなし、その行の月曜から始まる週(月曜始まり)
  に寄せる(BANDAI_RULE)。根拠(実データ、推測を含む):
    * 1日が水曜の月(2025年1月・2026年7月)に「第5週」がある → 月の最初の月曜から数える方式ではない。
    * 1日が日曜の月(2025年6月・2026年2月・3月・11月)はどれも第1〜4週だけで、第1週に25〜44件並ぶ。
      月曜始まりで「1日を含む週」を数えると第1週がほぼ前月の週(例 2026年3月→2月23日〜3月1日)になり不自然。
      日曜始まりなら第1週＝1日〜7日、第5週は月末の2〜3日だけで、載っていないことと矛盾しない。
  日曜始まりの週(日〜土)を月曜始まり(月〜日)に寄せるので、1日だけずれる。
- 「未定」と、週の無い先出し(タカラトミーアーツ「1月発売予定」)は週なし(tbd)。見出しの無い古い形式(タカラトミーアーツの2020年ごろ)も週なし。
"""

from __future__ import annotations

import datetime
import re
import unicodedata

BANDAI_RULE = "その月の1日を含む週（日曜始まりのカレンダーの行）を第1週とみなし、その週の月曜から始まる週に寄せる"


def monday_of(d: datetime.date) -> datetime.date:
    return d - datetime.timedelta(days=d.weekday())


def _year_for(page_ym: str, month: int) -> int:
    """ページの年月と見出しの月から年を決める(12月のページに1月の見出し、などの年またぎに対応)。"""
    y, m = map(int, page_ym.split("-"))
    if month - m > 6:
        return y - 1
    if m - month > 6:
        return y + 1
    return y


def parse_week(maker: str, page_ym: str, label: str | None) -> dict:
    """→ {"week": "YYYY-MM-DD" | None, "tbd": bool, "known": bool, "shifted": bool}。
    known=False は見出しの形が想定外(週は None)。tbd は公式が「未定」。"""
    if label is None:
        return {"week": None, "tbd": False, "known": True, "shifted": False}
    t = unicodedata.normalize("NFKC", label).replace(" ", "")
    if t.startswith("未定"):
        return {"week": None, "tbd": True, "known": True, "shifted": False}
    # 週の無い先出し(タカラトミーアーツ「1月発売予定」など)。月だけ分かっている「週未定」として扱う
    if re.fullmatch(r"\d{1,2}月(?:発売予定|発売|より順次|予定)", t):
        return {"week": None, "tbd": True, "known": True, "shifted": False}
    if maker == "bandai":
        m = re.match(r"(\d{1,2})月第(\d)週", t)
        if m:
            month, n = int(m.group(1)), int(m.group(2))
            if 1 <= month <= 12 and 1 <= n <= 6:
                first = datetime.date(_year_for(page_ym, month), month, 1)
                sunday = first - datetime.timedelta(days=(first.weekday() + 1) % 7)  # 1日を含む日曜始まりの行
                mon = sunday + datetime.timedelta(days=1, weeks=n - 1)
                return {"week": mon.isoformat(), "tbd": False, "known": True, "shifted": False}
    elif maker == "tta":
        m = re.match(r"(\d{1,2})月(\d{1,2})日週", t)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            try:
                d = datetime.date(_year_for(page_ym, month), month, day)
            except ValueError:
                return {"week": None, "tbd": False, "known": False, "shifted": False}
            mon = monday_of(d)
            return {"week": mon.isoformat(), "tbd": False, "known": True, "shifted": mon != d}
    return {"week": None, "tbd": False, "known": False, "shifted": False}


def week_range_label(week: str) -> str:
    """'2026-12-21' → '12月21日〜27日'(月またぎは '12月28日〜1月3日')。"""
    mon = datetime.date.fromisoformat(week)
    sun = mon + datetime.timedelta(days=6)
    if sun.month == mon.month:
        return f"{mon.month}月{mon.day}日〜{sun.day}日"
    return f"{mon.month}月{mon.day}日〜{sun.month}月{sun.day}日"


def week_title(week: str) -> str:
    """'2026-12-21' → '2026年12月21日の週'。"""
    mon = datetime.date.fromisoformat(week)
    return f"{mon.year}年{mon.month}月{mon.day}日の週"
