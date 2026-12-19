"""読書メーターの「話題の本」「人気の本」ランキングから候補を作る。

流れ: ランキングページ → 各本のページ(/books/番号) → Amazonリンクの10桁の識別子 → ISBN-13。
10桁がISBN-10でない（B0…など）ときは候補にしない。ISBNはあとでopenBDで確かめる。
取得は1日1回、ページ間は数秒あける（サイトに負担をかけない）。
"""
from __future__ import annotations
import html
import re
import time
from datetime import date
from typing import Callable

from .collect import isbn13_valid
from .models import Candidate

BASE = "https://bookmeter.com"
SOURCE = "読書メーターで話題"
RANKING_URLS = [f"{BASE}/"]   # トップの「話題の本」だけを使う

_LINK_RE = re.compile(r'<a\b[^>]*href="(/books/(\d+))"[^>]*>(.*?)</a>', re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/ASIN/|asin=)([0-9]{9}[0-9X])", re.I)
_SERIES_RE = re.compile(r"\s*[(（][^)）]*[)）]\s*$")


def isbn10_to_13(s: str) -> str | None:
    s = s.upper()
    if len(s) != 10 or not (s[:9].isdigit() and (s[9].isdigit() or s[9] == "X")):
        return None
    total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
    if total % 11 != 0:
        return None
    core = "978" + s[:9]
    check = (10 - sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core)) % 10) % 10
    n = core + str(check)
    return n if isbn13_valid(n) else None


def trending_section(page: str) -> str:
    """「話題の本」以降だけを返す（「人気の本」は発売から時間がたつ本が多いので使わない）。"""
    i = page.find("話題の本")
    return page[i:] if i >= 0 else page


def parse_ranking(page: str) -> list[tuple[str, str]]:
    """[(本のページのパス, 書名)]。同じ本は先の1回だけ。書名がないリンクは飛ばす。"""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for path, _id, inner in _LINK_RE.findall(page):
        title = html.unescape(_TAG_RE.sub("", inner)).strip()
        if not title or path in seen:
            continue
        seen.add(path)
        out.append((path, _SERIES_RE.sub("", title)))
    return out


def parse_book_page(page: str) -> str | None:
    """本のページのAmazonリンクからISBN-13を取る。取れなければNone。"""
    for m in _ASIN_RE.finditer(html.unescape(page).replace("%2F", "/")):
        n = isbn10_to_13(m.group(1))
        if n:
            return n
    return None


_REG_RE = re.compile(r'登録数</dt>\s*<dd[^>]*>\s*<span[^>]*>(\d+)</span>')
_PAGES_RE = re.compile(r'ページ数</dt>\s*<dd[^>]*>\s*<span>(\d+)</span>')
_SUMMARY_RE = re.compile(r'<div class="book-summary__default">(.*?)</div>', re.S)
_BINDING_RE = re.compile(r'<p class="current-book-detail__binding-name">形式：([^<]{1,12})</p>')


def parse_book_details(page: str) -> dict:
    """本のページから、あらすじ・登録数（読んでいる/読みたい人の数）・ページ数・形式を取る。無い項目は空。"""
    def num(rx):
        m = rx.search(page)
        return int(m.group(1)) if m else 0
    m = _SUMMARY_RE.search(page)
    summary = ""
    if m:
        summary = html.unescape(_TAG_RE.sub("", re.sub(r"<br\s*/?>", " ", m.group(1))))
        summary = re.sub(r"\s+", " ", summary).strip()
    b = _BINDING_RE.search(page)
    return {"summary": summary, "registrations": num(_REG_RE), "pages": num(_PAGES_RE),
            "binding": b.group(1).strip() if b else ""}


def collect_bookmeter(fetch: Callable[[str], str], today: date,
                      limit: int = 40, delay: float = 3.0,
                      sleep: Callable[[float], None] = time.sleep,
                      details: dict | None = None) -> list[Candidate]:
    """details を渡すと、{isbn: 本の詳細} をそこに入れる（同じページから取るので、追加の読み込みはない）。"""
    """ランキングの本を最大limit冊まで候補にする。1冊の失敗は飛ばして続ける。"""
    entries: list[tuple[str, str]] = []
    for url in RANKING_URLS:
        try:
            entries += parse_ranking(trending_section(fetch(url)))
        except Exception:
            continue
    out: list[Candidate] = []
    seen: set[str] = set()
    for rank, (path, title) in enumerate(entries[:limit], 1):
        if path in seen:
            continue
        seen.add(path)
        sleep(delay)
        try:
            page = fetch(BASE + path)
            isbn = parse_book_page(page)
        except Exception:
            continue
        if isbn and details is not None:
            details[isbn] = parse_book_details(page)
        if isbn:
            out.append(Candidate(title, isbn, SOURCE, BASE + path, today.isoformat(), rank))
    return out
