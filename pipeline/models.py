from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class Candidate:
    title: str            # 記事中の書名（不明なら空）
    isbn: str | None      # 正規化済みISBN-13（不明ならNone）
    source: str           # 収集元の名前（例: 朝の情報番組の公式サイト）
    source_url: str       # 言及の根拠となるURL
    mentioned_on: str     # 言及日 YYYY-MM-DD
    rank: int = 0         # 収集元のランキング順位（1が最上位。順位がない収集元は0）
    headline: str = ""    # 言及した記事の見出し（誰が・どの番組で紹介したかが分かる。無ければ空）


@dataclass
class BookInfo:
    isbn: str
    title: str
    author: str
    publisher: str
    pubdate: str
    cover: str            # 空文字のことがある
    description: str      # 空文字のことがある


@dataclass
class Verified:
    candidate: Candidate
    book: BookInfo | None
    ok: bool
    reason: str                       # 不採用の理由（採用なら空）
    evidence: list[str] = field(default_factory=list)  # 根拠つき割合の「根拠」
