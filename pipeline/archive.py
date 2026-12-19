"""これまでの掲載（data/<日付>/picks-*.json）を集めて、本ごとの履歴にする。

各日は、その日の最後の実行（picks-HHMM.json の最大）を、その日の掲載とみなす。
"""
from __future__ import annotations
import json
from pathlib import Path


def _day_picks(day_dir: Path) -> list[dict]:
    files = sorted(day_dir.glob("picks-*.json"))
    if not files:
        files = sorted(day_dir.glob("picks.json"))
    if not files:
        return []
    try:
        return json.loads(files[-1].read_text())
    except ValueError:
        return []


def load_history(data_dir: Path) -> dict[str, dict]:
    """isbn → 本の情報。first／last（掲載の最初・最後の日）、days（掲載した日）、evidence（根拠の全部）を足す。"""
    books: dict[str, dict] = {}
    if not data_dir.exists():
        return books
    for day_dir in sorted(p for p in data_dir.iterdir() if p.is_dir() and len(p.name) == 10):
        for b in _day_picks(day_dir):
            isbn = "".join(c for c in b.get("isbn", "") if c.isdigit())
            if not isbn:
                continue
            cur = books.get(isbn)
            if cur is None:
                cur = dict(b)
                cur["isbn"] = isbn
                cur["days"] = []
                cur["evidence"] = []
                books[isbn] = cur
            else:   # 新しい日の情報で、表紙・紹介文を埋める（あるものは消さない）
                for k in ("cover", "description", "title", "author", "publisher", "rakuten", "bookmeter", "blurb"):
                    if b.get(k):
                        cur[k] = b[k]
            if day_dir.name not in cur["days"]:
                cur["days"].append(day_dir.name)
            for e in b.get("evidence", []):
                if e not in cur["evidence"]:
                    cur["evidence"].append(e)
            cur["first"], cur["last"] = cur["days"][0], cur["days"][-1]
    return books


def by_day(books: dict[str, dict]) -> dict[str, list[dict]]:
    """掲載した日 → その日に載った本（新しい日が先）。"""
    days: dict[str, list[dict]] = {}
    for b in books.values():
        for d in b["days"]:
            days.setdefault(d, []).append(b)
    return dict(sorted(days.items(), reverse=True))
