"""楽天ブックスの公式データ（書籍検索API）から、あらすじ・レビュー評価・判型・発売日を取る。

キーは /etc/book-select.env の RAKUTEN_APP_ID と RAKUTEN_ACCESS_KEY。無ければ何もしない。
毎時動くので、1冊につき1日1回だけ問い合わせる（data/rakuten-cache.json に残す）。
"""
from __future__ import annotations
import json
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Callable

ENDPOINT = "https://openapi.rakuten.co.jp/services/api/BooksBook/Search/20170404"
SIZES = {"1": "単行本", "2": "文庫", "3": "新書", "4": "全集・双書", "5": "事典・辞典",
         "6": "図鑑", "7": "絵本", "9": "コミック", "10": "ムック"}

Fetch = Callable[[str, dict], str]


def default_fetch(url: str, headers: dict) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "bookselect.jp", **headers})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8")


def parse(body: str) -> dict | None:
    """検索結果の1件目を、サイトで使う形にする。見つからなければNone。"""
    items = (json.loads(body) or {}).get("Items") or []
    if not items:
        return None
    it = items[0].get("Item", items[0])   # formatVersion 1/2 のどちらでも読む
    try:
        avg = float(it.get("reviewAverage") or 0)
    except ValueError:
        avg = 0.0
    return {
        "caption": (it.get("itemCaption") or "").strip(),
        "review_count": int(it.get("reviewCount") or 0),
        "review_average": round(avg, 1),
        "size": SIZES.get(str(it.get("size") or ""), ""),
        "sales_date": (it.get("salesDate") or "").strip(),
    }


def lookup(isbn: str, app_id: str, access_key: str, fetch: Fetch = default_fetch) -> dict | None:
    q = urllib.parse.urlencode({"applicationId": app_id, "isbn": isbn, "format": "json",
                                "formatVersion": 2, "elements": "itemCaption,reviewCount,reviewAverage,size,salesDate"})
    return parse(fetch(f"{ENDPOINT}?{q}", {"accessKey": access_key}))


def enrich(picks: list[dict], env: dict, cache_file: Path, today: date,
           fetch: Fetch = default_fetch, delay: float = 1.0) -> int:
    """picksに rakuten（あらすじ・評価など）を足す。足した冊数を返す。失敗しても止めない。"""
    app_id, key = env.get("RAKUTEN_APP_ID", ""), env.get("RAKUTEN_ACCESS_KEY", "")
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    added = 0
    for b in picks:
        isbn = "".join(c for c in b.get("isbn", "") if c.isdigit())
        if not isbn:
            continue
        hit = cache.get(isbn)
        if (not hit or hit.get("day") != today.isoformat()) and app_id and key:
            try:
                info = lookup(isbn, app_id, key, fetch)
                hit = {"day": today.isoformat(), "info": info}
                cache[isbn] = hit
                time.sleep(delay)
            except Exception as e:   # 楽天が落ちていても、ページ作りは続ける
                print("rakuten failed:", isbn, e)
        if hit and hit.get("info"):
            b["rakuten"] = hit["info"]
            if not b.get("description") and hit["info"]["caption"]:
                b["description"] = hit["info"]["caption"]
            added += 1
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache, ensure_ascii=False))
    return added
