from __future__ import annotations
from collections import defaultdict
from datetime import date

from .models import BookInfo, Verified


def unpublishable(book: BookInfo, today: date) -> str:
    """公開してはいけない本の理由を返す（問題なければ空文字）。"""
    if "（仮" in book.title or "(仮" in book.title:
        return "書名が仮題"
    digits = "".join(c for c in book.pubdate if c.isdigit())
    if len(digits) >= 6:
        year, month = int(digits[:4]), int(digits[4:6])
        day = int(digits[6:8]) if len(digits) >= 8 else 1
        try:
            if date(year, month, day) > today:
                return "まだ発売されていない"
        except ValueError:
            pass
    return ""


def choose(verified: list[Verified], published: set[str], today: date, n: int = 8) -> list[dict]:
    """確かめ済みの候補を本ごとにまとめ、話題の強さ順に n 冊選ぶ。"""
    groups: dict[str, list[Verified]] = defaultdict(list)
    for v in verified:
        if v.ok and v.book and v.book.isbn not in published and not unpublishable(v.book, today):
            groups[v.book.isbn].append(v)
    ranked = []
    for isbn, vs in groups.items():
        urls = {v.candidate.source_url for v in vs}
        sources = {v.candidate.source for v in vs}
        latest = max(date.fromisoformat(v.candidate.mentioned_on) for v in vs)
        freshness = max(0, 14 - (today - latest).days)           # 新しいほど高い（最大14）
        heat = min(len(urls), 5) * 10 + min(len(sources), 3) * 10 + freshness
        ranked.append({
            "isbn": isbn,
            "title": vs[0].book.title,
            "author": vs[0].book.author,
            "publisher": vs[0].book.publisher,
            "cover": vs[0].book.cover,
            "description": vs[0].book.description,
            "heat": heat,
            "when": latest.isoformat(),
            "media": sorted(sources),
            "evidence": [e for v in vs for e in v.evidence],
        })
    ranked.sort(key=lambda r: (-r["heat"], r["isbn"]))
    for i, r in enumerate(ranked[:n], 1):
        r["rank"] = i
    return ranked[:n]
