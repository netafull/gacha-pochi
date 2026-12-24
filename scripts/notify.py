#!/usr/bin/env python3
"""ntfy (https://ntfy.sh/) で新作の要約・失敗を知らせる(キャンペーンポチの notify.py と同じ方針を簡略化)。

1日1回の実行なので、通知の設計は単純にしてある:
  ・失敗したら毎回鳴らす(--failure)
  ・成功して、新しく載ったシリーズ・スケジュールから外れたシリーズ・延期のお知らせ・警告があれば要約を送る(--summary)

「今回の新規」は日付ではなく、crawl.py が実行ごとに書く data/run_summary.json(gitには入れない)から数える。
トピック名は GitHub Secrets (NTFY_TOPIC) で管理し、リポジトリには書かない
(公開リポジトリなので、トピック名が漏れると誰でも通知を送りつけられる)。

使い方:
  python3 scripts/notify.py --summary   要約を送る(すべて0件なら送らない)
  python3 scripts/notify.py --failure   更新が失敗したことを知らせる

必要な環境変数:
  NTFY_TOPIC : ntfyのトピック名 (未設定なら何もしない)
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

SITE_NAME = "ガチャポチ"
ROOT = Path(__file__).resolve().parent.parent
RUN_SUMMARY = ROOT / "data" / "run_summary.json"


def send(topic: str, title: str, message: str, click: str = "", priority: int = 0) -> None:
    payload: dict = {"topic": topic, "title": title, "message": message}
    if click:
        payload["click"] = click
    if priority:
        payload["priority"] = priority
    req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10):
        pass


def _run_click() -> str:
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    return f"{server}/{repo}/actions/runs/{run_id}" if repo and run_id else ""


def read_run_summary(path: Path | None = None) -> dict:
    try:
        data = json.loads((path or RUN_SUMMARY).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {
        "new": {k: int(v) for k, v in (data.get("new") or {}).items()},
        "gone": int(data.get("gone") or 0),
        "notices": int(data.get("notices") or 0),
        "detail_failed": int(data.get("detail_failed") or 0),
        "warnings": list(data.get("warnings") or []),
    }


def build_message(s: dict) -> tuple[str, str] | None:
    """(タイトル, 本文)。新規・外れ・お知らせ・警告がすべて無ければ None。"""
    n_new = sum(s["new"].values())
    if not (n_new or s["gone"] or s["notices"] or s["warnings"]):
        return None
    head, parts = [], []
    if n_new:
        head.append(f"新作 {n_new}件")
        parts.append("新規: " + " / ".join(f"{k} {v}件" for k, v in s["new"].items() if v))
    if s["gone"]:
        head.append(f"スケジュールから外れた {s['gone']}件")
        parts.append(f"公式スケジュールから外れた掲載 {s['gone']}件(延期・中止の可能性。各ページの記録の更新に残しています)")
    if s["notices"]:
        head.append(f"延期のお知らせ {s['notices']}件")
    if s["detail_failed"]:
        parts.append(f"詳細ページの取得・読み取りに失敗 {s['detail_failed']}件(翌日に自動で再試行)")
    if s["warnings"]:
        head.append("警告あり")
        parts.append("警告: " + " / ".join(s["warnings"][:5]) + (" ほか" if len(s["warnings"]) > 5 else ""))
    return f"{SITE_NAME}: " + "・".join(head), "今回の巡回の結果。" + "　".join(parts)


def main() -> int:
    args = sys.argv[1:]
    topic = os.environ.get("NTFY_TOPIC", "")
    if not topic:
        print("NTFY_TOPIC未設定のため通知はスキップします")
        return 0
    if "--summary" in args:
        msg = build_message(read_run_summary())
        if msg is None:
            print("新規・変化とも0件のため通知はスキップします")
            return 0
        try:
            send(topic, msg[0], msg[1], _run_click())
            print(f"要約を通知しました: {msg[0]}")
        except (urllib.error.URLError, OSError) as e:
            print(f"[warn] ntfy通知に失敗しました: {e}", file=sys.stderr)
        return 0
    if "--failure" in args:
        try:
            send(topic, f"{SITE_NAME}: 更新に失敗しました",
                 "本日の巡回が失敗しました。サイトは前回の内容のままです。実行ログを確認してください"
                 "(ブロック・歯止めで止まった場合は回避せず運営者が判断します)。", _run_click(), 4)
            print("失敗を通知しました")
        except (urllib.error.URLError, OSError) as e:
            print(f"[warn] ntfy通知に失敗しました: {e}", file=sys.stderr)
        return 0
    print("usage: notify.py --summary|--failure", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
