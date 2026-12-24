#!/usr/bin/env python3
"""HTTP取得の共通部分(100均ポチ・キャンペーンポチの fetch.py と同じ方針)。

正直なUser-Agentで、タイムアウトとリトライ(1回まで)を入れる。ブロック(401・403・429・チャレンジ画面)は
UA偽装などの回避策に切り替えず、BlockedError として呼び出し側に伝えて止める。回避するかどうかは運営者が判断する。
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request

# 日次巡回のUA(既存ポチの流儀: <サイト名>/1.0 (+サイトURL))。偽装UAは使わない
USER_AGENT = "GachaPochi/1.0 (+https://gacha.netaful.jp/)"
TIMEOUT = 30


class BlockedError(Exception):
    """明確にブロックされたと判断できる応答。status は 401・403・429、チャレンジ画面は None。"""

    def __init__(self, message: str = "", status: int | None = None):
        super().__init__(message)
        self.status = status


def looks_like_challenge(body: bytes) -> bool:
    low = body[:4000].lower()
    return any(s in low for s in (b"just a moment", b"cf-chl", b"incapsula", b"_incap_",
                                  b"request unsuccessful", b"access denied", b"request blocked"))


def fetch_text(url: str, user_agent: str = USER_AGENT, retries: int = 1) -> str:
    """HTMLを1回取得して文字列で返す(失敗時は retries 回までやり直す)。"""
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "text/html"})
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                body = res.read()
                charset = res.headers.get_content_charset() or "utf-8"
            if looks_like_challenge(body):
                raise BlockedError(f"challenge page detected: {url}")
            return body.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 429):
                raise BlockedError(f"HTTP {e.code}: {url}", status=e.code) from e
            last_err = e
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeDecodeError, LookupError) as e:
            last_err = e
        if attempt < retries:
            time.sleep(10 * (attempt + 1))
    raise last_err or RuntimeError(f"fetch failed: {url}")


class Getter:
    """リクエストの間隔と回数の上限を守る取得係(ホストを問わず、直前のリクエストから interval 秒空ける)。"""

    class LimitReached(Exception):
        pass

    def __init__(self, interval: float, max_requests: int, user_agent: str = USER_AGENT, fetcher=None):
        self.interval, self.max_requests, self.user_agent = interval, max_requests, user_agent
        self.fetcher = fetcher or fetch_text
        self.count = 0
        self._last = 0.0
        self.log: list[str] = []

    def remaining(self) -> int:
        return self.max_requests - self.count

    def get(self, url: str) -> str:
        if self.count >= self.max_requests:
            raise Getter.LimitReached(f"リクエスト上限({self.max_requests})に達しました")
        wait = self.interval - (time.monotonic() - self._last)
        if self.count and wait > 0:
            time.sleep(wait)
        self.count += 1
        self.log.append(url)
        try:
            return self.fetcher(url, user_agent=self.user_agent)
        finally:
            self._last = time.monotonic()
