"""Book Bang（新潮社の書評まとめサイト）の書評から候補を作る。

新聞（読売・東京など）や雑誌に載った書評が、掲載元・評者の名前・ISBNつきで公開されている。
「読売新聞の書評で、◯◯さん（肩書）が紹介」と、誰がどこで取り上げたかを具体的に出せる。
記事の本文は使わない（掲載元・評者・ISBN・記事へのリンクだけを使う）。
書評ページは1件につき1回だけ読み、data/bookbang.json に残す。ページ間は数秒あける。
"""
from __future__ import annotations
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable

from .collect import isbn13_valid
from .models import Candidate

FEED = "https://www.bookbang.jp/review/rss"
JST = timezone(timedelta(hours=9))

_OUTLET_RE = re.compile(r'<ul class="categories_list">\s*<li><a [^>]*>([^<]+)</a>', re.S)
_REVIEWER_RE = re.compile(r'<p class="reviewer">\s*［レビュアー］\s*(?:<a [^>]*>)?([^<（]+)(?:</a>)?\s*(（[^）<]{1,40}）)?', re.S)
_ISBN_RE = re.compile(r"<dt>ISBN</dt>\s*<dd>\s*(97[89]\d{10})\s*</dd>")


def parse_feed(xml_text: str) -> list[tuple[str, str]]:
    """[(記事URL, 日付YYYY-MM-DD)]。日付は日本時間。"""
    out = []
    for it in ET.fromstring(xml_text).iter("item"):
        link = (it.findtext("link") or "").strip()
        raw = (it.findtext("pubDate") or "").strip()
        try:
            day = parsedate_to_datetime(raw).astimezone(JST).date().isoformat()
        except (TypeError, ValueError):
            continue
        if link.startswith("https://www.bookbang.jp/review/article/"):
            out.append((link, day))
    return out


def parse_article(page: str) -> dict | None:
    """掲載元・評者・ISBNを取る。どれかが無い記事（インタビュー等）はNone。"""
    o, r = _OUTLET_RE.search(page), _REVIEWER_RE.search(page)
    isbns = [i for i in _ISBN_RE.findall(page) if isbn13_valid(i)]
    if not (o and isbns):
        return None
    outlet = html.unescape(o.group(1)).strip()
    name = html.unescape(r.group(1)).strip() if r else ""
    role = html.unescape(r.group(2) or "").strip() if r else ""
    if name and not role and name in outlet:   # 「カドブン」のように評者欄が媒体名だけのもの
        name = ""
    if not name and "新聞" not in outlet:      # 評者の分からない出版社の自社紹介は使わない
        return None
    return {"outlet": outlet, "reviewer": name, "role": role, "isbns": isbns}


def outlet_label(outlet: str) -> str:
    """『読売新聞』→『読売新聞の書評』、「新潮社 波」→「新潮社『波』」。"""
    if "新聞" in outlet:
        return f"{outlet}の書評"
    company, _, media = outlet.partition(" ")
    return f"{company}『{media}』" if media else outlet


def collect_bookbang(fetch: Callable[[str], str], today: date, cache_file: Path,
                     max_age_days: int = 14, delay: float = 3.0,
                     sleep: Callable[[float], None] = time.sleep) -> list[Candidate]:
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    try:
        entries = parse_feed(fetch(FEED))
    except Exception as e:   # 取れない日があっても、これまでに読んだ書評は使い続ける
        print("bookbang feed failed:", e)
        entries = []
    for link, day in entries:
        if link in cache:
            continue
        sleep(delay)
        try:
            info = parse_article(fetch(link))
        except Exception as e:
            print("bookbang article failed:", link, e)
            continue
        cache[link] = {"day": day, "info": info}
    oldest = (today - timedelta(days=max_age_days)).isoformat()
    cache = {k: v for k, v in cache.items() if v["day"] >= oldest}   # 古いものは捨てる
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(cache, ensure_ascii=False))
    out = []
    for link, v in cache.items():
        info = v["info"]
        if not info:
            continue
        source = outlet_label(info["outlet"])
        who = f"評者 {info['reviewer']}さん{info['role']}" if info["reviewer"] else ""
        for isbn in info["isbns"]:
            out.append(Candidate("", isbn, source, link, v["day"], headline=who))
    return out
