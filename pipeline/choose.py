from __future__ import annotations
import hashlib
import re
from collections import defaultdict
from datetime import date

from .bookmeter import SOURCE as BOOKMETER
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
REVIEW_SLOTS = 4          # 8冊のうち、書評など読書メーター以外で取り上げられた本の枠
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


def _mix(ranked: list[dict], n: int, cap: int) -> list[dict]:
    """読書メーターの本と、書評など（読書メーター以外でも取り上げられた本）を、交互に選ぶ。

    点数だけで競わせると、毎日「今日の日付」と順位の加点がつく読書メーターが必ず勝つため、枠を分けている。
    同じ出版社はcap冊まで、1本の記事から選ぶのは1冊まで。足りなければ、残りから点数順に埋める。
    """
    taken: list[dict] = []
    count: dict[str, int] = defaultdict(int)
    used_urls: set[str] = set()

    def next_from(reviewed: bool) -> dict | None:
        for r in ranked:
            k = publisher_key(r["publisher"])
            if (bool(r["_review_urls"]) == reviewed and r not in taken
                    and not (k and count[k] >= cap)
                    and not (reviewed and r["_review_urls"] <= used_urls)):
                return r
        return None

    reviews = 0
    while len(taken) < n:
        want_review = len(taken) % 2 == 1 and reviews < REVIEW_SLOTS
        r = next_from(want_review) or next_from(not want_review)
        if r is None:
            break
        taken.append(r)
        count[publisher_key(r["publisher"])] += 1
        used_urls |= r["_review_urls"]
        reviews += bool(r["_review_urls"])
    return (taken + [r for r in ranked if r not in taken])[:n]


def choose(verified: list[Verified], published: set[str], today: date, n: int = 8) -> list[dict]:
    """確かめ済みの候補を本ごとにまとめ、話題の強さをもとに n 冊選ぶ（書評などの枠つき）。"""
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
            "_review_urls": {v.candidate.source_url for v in vs if v.candidate.source != BOOKMETER},
            "when": latest.isoformat(),
            "media": sorted(sources),
            "evidence": [e for v in vs for e in v.evidence],
        })
    ranked.sort(key=lambda r: (-r["heat"], r["_rank"], _tiebreak(today, r["isbn"])))
    picks = _mix(ranked, n, MAX_PER_PUBLISHER)
    for i, r in enumerate(picks, 1):
        r["rank"] = i
        r.pop("_rank", None)
        r.pop("_review_urls", None)
    return picks
