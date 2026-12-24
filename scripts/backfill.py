#!/usr/bin/env python3
"""過去分の一括取得(初期データ作成用。日次の巡回では使わない)。

生のHTMLを --raw-dir(リポジトリの外)に保存する。生HTMLには公式の説明文が含まれるため、リポジトリには入れない。
取り込みは crawl.py --import-raw で行う(ネットワークは使わない)。

  lists/bandai-YYYY-MM.html   バンダイの発売スケジュール(月1リクエスト)
  lists/tta-YYYY-MM.html      タカラトミーアーツの発売カレンダー(月1リクエスト)
  details/bandai-<jan_code>.html / details/tta-<品番>.html   商品詳細(--details-months の月の分だけ)
  notices/tta-gacha.html      タカラトミーアーツのガチャトップ(おしらせ欄)

- 新しい月から古い月へさかのぼる。過去の月で「指定と違う月が返る」「0件」になったら、そのメーカーはそこで止める。
- リクエストの間隔は --interval 秒(既定6.5秒。6秒以上を守る)。メーカーを交互に取るので、同じホストへの間隔はさらに空く。
- 401・403・429・チャレンジ画面が出たら即停止する(保存済みのファイルはそのまま残り、再実行で続きから取る)。
"""

from __future__ import annotations

import argparse
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bandai_parse  # noqa: E402
import tta_parse  # noqa: E402
from fetch import BlockedError, Getter  # noqa: E402
from fileio import atomic_write_text  # noqa: E402

PARSERS = {"bandai": bandai_parse, "tta": tta_parse}


def months_desc(start: str, end: str) -> list[str]:
    """end から start まで(両端含む)を新しい順に。"""
    y, m = map(int, end.split("-"))
    sy, sm = map(int, start.split("-"))
    out = []
    while (y, m) >= (sy, sm):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def log(raw: Path, line: str) -> None:
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(raw / "backfill.log", "a", encoding="utf-8") as f:
        f.write(f"{stamp} {line}\n")
    print(line, flush=True)


def fetch_lists(getter: Getter, raw: Path, plan: dict[str, list[str]], today_ym: str) -> None:
    queues = {k: list(v) for k, v in plan.items()}
    stopped: set[str] = set()
    while any(queues[k] for k in queues if k not in stopped):
        for maker in list(queues):
            if maker in stopped or not queues[maker]:
                continue
            ym = queues[maker].pop(0)
            path = raw / "lists" / f"{maker}-{ym}.html"
            if path.exists():
                html = path.read_text(encoding="utf-8")
            else:
                url = PARSERS[maker].list_url(ym)
                html = getter.get(url)
                log(raw, f"GET {url} {len(html)}B")
            try:
                r = PARSERS[maker].parse_list(html)
            except Exception as e:  # noqa: BLE001
                if ym >= today_ym:
                    log(raw, f"{maker} {ym}: パースできない(先の月が未公開の可能性)ため保存しません({e})")
                    continue
                log(raw, f"{maker} {ym}: パースできないため、このメーカーはここで止めます({e})")
                stopped.add(maker)
                continue
            if r["ym"] != ym:
                if ym < today_ym:
                    log(raw, f"{maker} {ym}: 別の月({r['ym']})が返ったため、このメーカーはここで止めます")
                    stopped.add(maker)
                else:
                    log(raw, f"{maker} {ym}: 別の月({r['ym']})が返った(先の月が未公開)ため保存しません")
                continue
            if r["cards"] == 0 and ym < today_ym:
                log(raw, f"{maker} {ym}: 0件のため、このメーカーはここで止めます")
                stopped.add(maker)
                continue
            if not path.exists():
                atomic_write_text(path, html)
            log(raw, f"{maker} {ym}: {r['cards']}件 " + " / ".join(f"{g['label']}={len(g['items'])}" for g in r["groups"]))


def fetch_details(getter: Getter, raw: Path, months: list[str]) -> None:
    todo: dict[str, list[tuple[str, str]]] = {"bandai": [], "tta": []}
    for maker, mod in PARSERS.items():
        seen = set()
        for ym in months:
            path = raw / "lists" / f"{maker}-{ym}.html"
            if not path.exists():
                continue
            for g in mod.parse_list(path.read_text(encoding="utf-8"))["groups"]:
                for it in g["items"]:
                    key = it["jan_code"] if maker == "bandai" else it["code"]
                    if key in seen:
                        continue
                    seen.add(key)
                    if not (raw / "details" / f"{maker}-{key}.html").exists():
                        todo[maker].append((key, mod.detail_url(key)))
    log(raw, f"詳細の取得予定: bandai {len(todo['bandai'])}件 / tta {len(todo['tta'])}件")
    while todo["bandai"] or todo["tta"]:
        for maker in ("bandai", "tta"):
            if not todo[maker]:
                continue
            key, url = todo[maker].pop(0)
            try:
                html = getter.get(url)
            except BlockedError:
                raise
            except Getter.LimitReached:
                raise
            except Exception as e:  # noqa: BLE001  1件の失敗では止めない(日次巡回が後で取り直す)
                log(raw, f"詳細の取得に失敗: {url} ({e})")
                continue
            atomic_write_text(raw / "details" / f"{maker}-{key}.html", html)
            log(raw, f"GET {url} {len(html)}B")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="ガチャポチの過去分を取得する(初期データ用)")
    ap.add_argument("--raw-dir", required=True, help="生HTMLの保存先(リポジトリの外)")
    ap.add_argument("--bandai", help="バンダイの月の範囲 YYYY-MM..YYYY-MM(古い側で0件になれば早めに止まる)")
    ap.add_argument("--tta", help="タカラトミーアーツの月の範囲 YYYY-MM..YYYY-MM")
    ap.add_argument("--details-months", nargs="*", default=[], help="詳細ページも取る月(YYYY-MM)")
    ap.add_argument("--notices", action="store_true", help="タカラトミーアーツのおしらせ欄も保存する")
    ap.add_argument("--interval", type=float, default=6.5)
    ap.add_argument("--max-requests", type=int, default=600, help="安全上限")
    ap.add_argument("--user-agent", default="GachaPochi/1.0 (+https://gacha.netaful.jp/)")
    args = ap.parse_args(argv)
    if args.interval < 6:
        ap.error("--interval は6秒以上にしてください")
    raw = Path(args.raw_dir)
    for sub in ("lists", "details", "notices"):
        (raw / sub).mkdir(parents=True, exist_ok=True)
    getter = Getter(args.interval, args.max_requests, args.user_agent)
    today_ym = datetime.date.today().strftime("%Y-%m")
    plan = {}
    for maker in ("bandai", "tta"):
        spec = getattr(args, maker)
        if spec:
            a, b = spec.split("..")
            plan[maker] = months_desc(a, b)
    try:
        if plan:
            fetch_lists(getter, raw, plan, today_ym)
        if args.details_months:
            fetch_details(getter, raw, args.details_months)
        if args.notices:
            p = raw / "notices" / "tta-gacha.html"
            html = getter.get(tta_parse.NOTICE_PAGE)
            atomic_write_text(p, html)
            log(raw, f"GET {tta_parse.NOTICE_PAGE} {len(html)}B")
    except BlockedError as e:
        log(raw, f"STOP ブロックされたため停止しました(status={e.status}): {e}")
        return 1
    except Getter.LimitReached as e:
        log(raw, f"STOP {e}")
        return 1
    log(raw, f"完了。リクエスト {getter.count}回")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
