from __future__ import annotations
import re
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime

from .models import Candidate

_ISBN_RE = re.compile(r"97[89](?:[- ]?\d){10}")
_TITLE_RE = re.compile(r"『([^』]{1,80})』")


def isbn13_valid(s: str) -> bool:
    if len(s) != 13 or not s.isdigit():
        return False
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s[:12]))
    return (10 - total % 10) % 10 == int(s[12])


def extract_isbns(text: str) -> list[str]:
    out: list[str] = []
    for m in _ISBN_RE.finditer(text):
        n = re.sub(r"[- ]", "", m.group(0))
        if isbn13_valid(n) and n not in out:
            out.append(n)
    return out


def extract_titles(text: str) -> list[str]:
    return [t.strip() for t in _TITLE_RE.findall(text) if t.strip()]


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_feed(xml_text: str) -> list[dict]:
    """RSS 2.0 と Atom の項目を {title, link, body, date} にそろえる。"""
    root = ET.fromstring(xml_text)
    items = []
    for el in root.iter():
        if _strip_ns(el.tag) not in ("item", "entry"):
            continue
        d = {"title": "", "link": "", "body": "", "date": ""}
        for ch in el:
            t = _strip_ns(ch.tag)
            if t == "title":
                d["title"] = (ch.text or "").strip()
            elif t == "link":
                d["link"] = (ch.get("href") or ch.text or "").strip()
            elif t in ("description", "summary", "content", "encoded"):
                d["body"] += " " + "".join(ch.itertext())
            elif t in ("pubDate", "updated", "published", "date"):
                d["date"] = (ch.text or "").strip()
        items.append(d)
    return items


def _to_iso(raw: str, fallback: date) -> str:
    if raw:
        try:
            return parsedate_to_datetime(raw).date().isoformat()
        except (TypeError, ValueError):
            if re.match(r"\d{4}-\d{2}-\d{2}", raw):
                return raw[:10]
    return fallback.isoformat()


MEDIA_KEYWORDS = ("紹介", "放送", "出演", "掲載", "書評", "取り上げ", "話題", "重版", "受賞")


BOOK_HINTS = ("書籍", "重版", "出版", "文庫", "新書", "単行本", "著者", "ISBN")


def collect(feeds: dict[str, str], today: date,
            keywords: tuple[str, ...] | None = None,
            book_hints: tuple[str, ...] | None = None) -> list[Candidate]:
    """feeds: {収集元の名前: フィードのXML文字列}。1つの収集元が壊れていても他は続ける。"""
    out: list[Candidate] = []
    for source, xml_text in feeds.items():
        try:
            items = parse_feed(xml_text)
        except ET.ParseError:
            continue
        for it in items:
            text = f"{it['title']} {it['body']}"
            if keywords and not any(k in text for k in keywords):
                continue   # メディアでの話題を示す言葉がない記事は候補にしない
            if book_hints and not any(k in text for k in book_hints):
                continue   # 本の話ではない記事（全業種のフィード対策）
            when = _to_iso(it["date"], today)
            for isbn in extract_isbns(text):
                out.append(Candidate("", isbn, source, it["link"], when, headline=it["title"]))
            for title in extract_titles(text):
                out.append(Candidate(title, None, source, it["link"], when, headline=it["title"]))
    return out
