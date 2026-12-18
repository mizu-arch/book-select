from __future__ import annotations
import hashlib
import re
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


MAX_PER_PUBLISHER = 2     # 8冊のうち、同じ出版社（グループ）は2冊まで
RANK_SPAN = 40            # 読書メーターの順位を点数にする幅（1位=20点、40位=0点）


def publisher_key(name: str) -> str:
    """同じ出版社グループを同じ名前にそろえる（角川系は全部まとめる）。空なら空。"""
    n = re.sub(r"[\s　・]", "", name or "").lower()
    if not n:
        return ""
    if n.startswith("kadokawa") or (n.startswith("角川") and "春樹" not in n) or n in (
            "エンターブレイン", "アスキーメディアワークス", "メディアファクトリー", "富士見書房", "中経出版"):
        return "kadokawa"
    return n


def _tiebreak(today: date, isbn: str) -> str:
    """同点のときの並び。ISBNの数字順だと出版社コードの小さい版元が毎回有利になるので、日ごとに変わる並びにする。"""
    return hashlib.sha1(f"{today.isoformat()}:{isbn}".encode()).hexdigest()


def _limit_per_publisher(ranked: list[dict], n: int, cap: int) -> list[dict]:
    """上位から順に取り、同じ出版社がcap冊を超える分は後回しにする。足りなければ後回し分で埋める。"""
    taken: list[dict] = []
    later: list[dict] = []
    count: dict[str, int] = defaultdict(int)
    for r in ranked:
        k = publisher_key(r["publisher"])
        if k and count[k] >= cap:
            later.append(r)
            continue
        count[k] += 1
        taken.append(r)
        if len(taken) == n:
            return taken
    return (taken + later)[:n]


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
        ranks = [v.candidate.rank for v in vs if v.candidate.rank > 0]
        best_rank = min(ranks) if ranks else 0
        rank_pts = max(0, RANK_SPAN + 1 - best_rank) // 2 if best_rank else 0   # 順位が高いほど加点（最大20）
        heat = min(len(urls), 5) * 10 + min(len(sources), 3) * 10 + freshness + rank_pts
        ranked.append({
            "isbn": isbn,
            "title": vs[0].book.title,
            "author": vs[0].book.author,
            "publisher": vs[0].book.publisher,
            "cover": vs[0].book.cover,
            "description": vs[0].book.description,
            "heat": heat,
            "_rank": best_rank or 999,
            "when": latest.isoformat(),
            "media": sorted(sources),
            "evidence": [e for v in vs for e in v.evidence],
        })
    ranked.sort(key=lambda r: (-r["heat"], r["_rank"], _tiebreak(today, r["isbn"])))
    picks = _limit_per_publisher(ranked, n, MAX_PER_PUBLISHER)
    for i, r in enumerate(picks, 1):
        r["rank"] = i
        r.pop("_rank", None)
    return picks
