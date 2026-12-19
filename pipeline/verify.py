from __future__ import annotations
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Callable

from .models import BookInfo, Candidate, Verified

# 書名から ISBN を探す処理。国会図書館の検索などを後でここに差し込む（未実装なら None を返す）。
Resolver = Callable[[str], str | None]

_PUNCT = re.compile(r"[\s「」『』()（）・:：\-―－ー.。、,!！?？]")


def normalize(title: str) -> str:
    return _PUNCT.sub("", unicodedata.normalize("NFKC", title)).lower()


def title_matches(hint: str, official: str, threshold: float = 0.6) -> bool:
    a, b = normalize(hint), normalize(official)
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    return SequenceMatcher(None, a, b).ratio() >= threshold


def verify(
    c: Candidate,
    books: dict[str, BookInfo],
    today: date,
    resolver: Resolver | None = None,
    max_age_days: int = 14,
) -> Verified:
    """根拠がそろった候補だけ ok=True にする（根拠つき割合100%のための関門）。"""
    isbn = c.isbn
    if not isbn and c.title and resolver:
        isbn = resolver(c.title)
    if not isbn:
        return Verified(c, None, False, "ISBNを特定できない")
    book = books.get(isbn)
    if not book:
        return Verified(c, None, False, "書誌データに見つからない")
    if not c.source_url.startswith(("http://", "https://")):
        return Verified(c, book, False, "言及の出典URLがない")
    try:
        mentioned = date.fromisoformat(c.mentioned_on)
    except ValueError:
        return Verified(c, book, False, "言及日が不明")
    if mentioned > today:
        return Verified(c, book, False, "言及日が未来")
    if today - mentioned > timedelta(days=max_age_days):
        return Verified(c, book, False, f"言及が{max_age_days}日より古い")
    if c.title and not title_matches(c.title, book.title):
        return Verified(c, book, False, "記事の書名と書誌データの書名が合わない")
    head = re.sub(r"\s+", " ", c.headline).replace("「", "『").replace("」", "』").strip()[:80]
    where = f"{c.source}「{head}」" if head else c.source
    when = f"{c.mentioned_on}・{c.rank}位" if c.rank else c.mentioned_on
    evidence = [f"{where}で言及（{when}）: {c.source_url}",
                f"書誌データで確認: {book.title} / {book.publisher}"]
    return Verified(c, book, True, "", evidence)
