from __future__ import annotations
import json
import urllib.request
from typing import Callable, Iterable

from .models import BookInfo

API = "https://api.openbd.jp/v1/get?isbn="
Fetch = Callable[[str], str]


def default_fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "bookselect-pipeline/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8")


def parse_record(rec: dict | None) -> BookInfo | None:
    """openBDの1件分。未登録ならNone。表紙・あらすじは空のことがある。"""
    if not rec:
        return None
    s = rec.get("summary") or {}
    isbn = s.get("isbn") or ""
    if not isbn or not s.get("title"):
        return None
    desc = ""
    coll = (rec.get("onix") or {}).get("CollateralDetail") or {}
    for tc in coll.get("TextContent") or []:
        if tc.get("TextType") in ("02", "03") and tc.get("Text"):
            desc = tc["Text"]
            break
    return BookInfo(
        isbn=isbn,
        title=s.get("title", ""),
        author=s.get("author", ""),
        publisher=s.get("publisher", ""),
        pubdate=s.get("pubdate", ""),
        cover=s.get("cover", "") or "",
        description=desc,
    )


def lookup(isbns: Iterable[str], fetch: Fetch = default_fetch, chunk: int = 200) -> dict[str, BookInfo]:
    """ISBNのリストを照合し、見つかったものだけ {isbn: BookInfo} で返す。"""
    uniq = sorted(set(isbns))
    found: dict[str, BookInfo] = {}
    for i in range(0, len(uniq), chunk):
        part = uniq[i:i + chunk]
        data = json.loads(fetch(API + ",".join(part)))
        for rec in data:                      # 並び順ではなく、書誌データ側のISBNで対応づける
            info = parse_record(rec)
            if info and info.isbn in part:
                found[info.isbn] = info
    return found
