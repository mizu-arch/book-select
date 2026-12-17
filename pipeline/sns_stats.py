"""Threadsの閲覧数を公式APIから取り、data/sns_stats.json に日ごとに貯める（ダッシュボード用）。

必要: THREADS_USER_ID, THREADS_ACCESS_TOKEN（投稿用と同じ）。閲覧数の取得にはトークンに
threads_manage_insights の権限が要る。足りない場合は理由を返す（呼び出し側がチャットに知らせる）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


def parse_views(resp: dict) -> int | None:
    for item in resp.get("data", []):
        if item.get("name") != "views":
            continue
        if "total_value" in item:
            return int(item["total_value"].get("value", 0))
        vals = item.get("values") or []
        if vals:
            return sum(int(v.get("value", 0)) for v in vals)
    return None


def fetch_day_views(uid: str, token: str, day: date, get=_get) -> int | None:
    since = int(datetime(day.year, day.month, day.day, tzinfo=JST).timestamp())
    until = since + 86400
    q = urllib.parse.urlencode({"metric": "views", "since": since, "until": until, "access_token": token})
    return parse_views(get(f"https://graph.threads.net/v1.0/{uid}/threads_insights?{q}"))


def update(data: Path, env: dict, today: date, get=_get) -> str:
    """前日と前々日の閲覧数を取り直して保存する。失敗時は理由の文字列、成功なら空文字。"""
    uid, token = env.get("THREADS_USER_ID"), env.get("THREADS_ACCESS_TOKEN")
    if not (uid and token):
        return "Threadsのキーが未設定です"
    f = data / "sns_stats.json"
    try:
        stats = json.loads(f.read_text()) if f.exists() else {}
    except ValueError:
        stats = {}
    series = stats.setdefault("Threads", {})
    try:
        for i in (2, 1):
            d = today - timedelta(days=i)
            v = fetch_day_views(uid, token, d, get)
            if v is not None:
                series[d.isoformat()] = v
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:200]
        return f"ThreadsのAPIが拒否しました（{e.code}）。権限（threads_manage_insights）かトークンの期限を確認します: {body}"
    except Exception as e:
        return f"Threadsの閲覧数を取得できませんでした: {e}"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(stats, ensure_ascii=False))
    return ""
