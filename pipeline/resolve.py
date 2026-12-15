"""書名からISBNを探す（国会図書館サーチのOpenSearch）。

見つからない・曖昧なときは None を返す（推測で選ばない）。
最終的な正しさは、あとでopenBDの書誌データと書名を突き合わせて確かめる。
"""
from __future__ import annotations
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import replace
from typing import Callable

from .bookmeter import isbn10_to_13
from .collect import extract_isbns
from .models import Candidate
from .verify import title_matches

API = "https://ndlsearch.ndl.go.jp/api/opensearch?cnt=5&title="
_ISBN10_RE = re.compile(r"(?<![\d-])(\d{9}[\dX])(?![\d])")


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _isbn_from(text: str) -> str | None:
    found = extract_isbns(text)
    if found:
        return found[0]
    for m in _ISBN10_RE.finditer(text.replace("-", "")):
        n = isbn10_to_13(m.group(1))
        if n:
            return n
    return None


def parse_opensearch(xml_text: str) -> list[tuple[str, str]]:
    """[(書名, ISBN-13)]。ISBNのない項目は除く。"""
    out: list[tuple[str, str]] = []
    for el in ET.fromstring(xml_text).iter():
        if _strip_ns(el.tag) != "item":
            continue
        title, isbn = "", None
        for ch in el:
            t = _strip_ns(ch.tag)
            if t == "title":
                title = (ch.text or "").strip()
            elif t == "identifier" and not isbn:
                isbn = _isbn_from(ch.text or "")
        if title and isbn:
            out.append((title, isbn))
    return out


def ndl_resolver(fetch: Callable[[str], str], delay: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep) -> Callable[[str], str | None]:
    cache: dict[str, str | None] = {}

    def resolve(title: str) -> str | None:
        if title in cache:
            return cache[title]
        sleep(delay)
        try:
            hits = parse_opensearch(fetch(API + urllib.parse.quote(title)))
        except Exception:
            hits = []
        matched = {isbn for t, isbn in hits if title_matches(title, t)}
        # 一致が1つに決まるときだけ採用（版違いなどで複数あれば決めない）
        cache[title] = matched.pop() if len(matched) == 1 else None
        return cache[title]

    return resolve


def resolve_candidates(cands: list[Candidate],
                       resolver: Callable[[str], str | None]) -> list[Candidate]:
    """書名だけの候補にISBNを付ける。付けられない候補はそのまま残す（verifyが不採用にする）。"""
    out = []
    for c in cands:
        if not c.isbn and c.title:
            c = replace(c, isbn=resolver(c.title))
        out.append(c)
    return out
