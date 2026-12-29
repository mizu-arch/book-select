"""nginxのアクセス記録から、前日のサイトの訪問状況をまとめる（毎朝の通知用）。"""
from __future__ import annotations

import gzip
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
LINE = re.compile(r'^(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) \S+ "([^"]*)" "([^"]*)"')
BOT = re.compile(r"bot|spider|crawl|slurp|curl|python|wget|monitor|uptime|headless|preview|facebookexternalhit", re.I)
BURST_WINDOW = timedelta(minutes=10)   # この時間内に
BURST_BOOKS = 5                         # この冊数を超えて中継ページを開いたら、巡回プログラムとみなす
PAGE_BURST = 20                         # この時間内に、この数を超えて違うページを開いたら、自動の巡回とみなす
PAGE_DAY_MAX = 50                       # 1日にこの回数を超えて開いた相手も、自動の巡回とみなす
ASSET = re.compile(r"\.(png|jpe?g|gif|svg|ico|css|js|txt|xml|webp|woff2?)$", re.I)


def read_lines(log_dir: Path, name: str = "access.log") -> list[str]:
    lines: list[str] = []
    for p in sorted(log_dir.glob(name + "*")):
        try:
            if p.suffix == ".gz":
                lines += gzip.open(p, "rt", errors="replace").read().splitlines()
            else:
                lines += p.read_text(errors="replace").splitlines()
        except OSError:
            continue
    return lines


def source_of(ref: str) -> str:
    host = urlparse(ref).netloc.lower().removeprefix("www.") if ref and ref != "-" else ""
    if not host or host == "bookselect.jp":
        return "直接・その他"
    if host in ("t.co", "x.com", "twitter.com", "com.twitter.android"):
        return "X"
    if "threads" in host:
        return "Threads"
    if host.startswith(("google.", "news.google.")) or "googlequicksearchbox" in host:
        return "Google検索"   # mail.google.com などは検索ではないので含めない
    if "search.yahoo" in host:
        return "Yahoo!検索"
    if host in ("bing.com", "cn.bing.com"):
        return "Bing検索"
    if host == "duckduckgo.com":
        return "DuckDuckGo検索"
    if "instagram" in host:
        return "Instagram"
    if host == "facebook.com" or host.endswith(".facebook.com"):
        return "Facebook"
    return host


def _is_burst(taps: list[tuple[datetime, str]]) -> bool:
    """短い時間に何冊ものリンクを開いているか。"""
    taps = sorted(taps)
    start = 0
    for end in range(len(taps)):
        while taps[end][0] - taps[start][0] > BURST_WINDOW:
            start += 1
        if len({isbn for _, isbn in taps[start:end + 1]}) > BURST_BOOKS:
            return True
    return False


def _automated(pages_ev: list[tuple[str, str, str]], times: list[datetime]) -> set[str]:
    """写真まで読み込んで人のように見えても、人には無理な量のページを開く相手。"""
    seen: dict[str, list[tuple[datetime, str]]] = {}
    for (ip, path, _), when in zip(pages_ev, times):
        seen.setdefault(ip, []).append((when, path))
    auto = set()
    for ip, t in seen.items():
        t.sort()
        start = 0
        for end in range(len(t)):
            while t[end][0] - t[start][0] > BURST_WINDOW:
                start += 1
            if len({p for _, p in t[start:end + 1]}) > PAGE_BURST:
                auto.add(ip)
                break
        if len(t) > PAGE_DAY_MAX:
            auto.add(ip)
    return auto


def _count_clicks(taps: dict[str, list[tuple[datetime, str]]], human: set[str]) -> Counter:
    """人が押したとみられるクリックだけを、同じ人・同じ本は1日1回として数える。"""
    clicks: Counter = Counter()
    for ip, t in taps.items():
        if ip in human and not _is_burst(t):
            clicks.update({isbn for _, isbn in t})
    return clicks


def summarize(lines: list[str], day: date) -> dict:
    """その日の訪問を数える。名乗らない巡回プログラムを除くため、人とみなすのは次のどちらかだけ。
    ①ページの写真（/hero.jpg）まで読み込んだ  ②SNS・検索などの参照元から来た。
    楽天ブックスへのリンクを開いただけでは人とみなさない（参照元を名乗って全リンクを開く巡回プログラムがあるため）。"""
    pages_ev: list[tuple[str, str, str]] = []   # (ip, path, source)
    times: list[datetime] = []
    human: set[str] = set()
    taps: dict[str, list[tuple[datetime, str]]] = {}   # ip → 楽天ブックスへのリンクを開いた時刻と本
    for ln in lines:
        m = LINE.match(ln)
        if not m:
            continue
        ip, ts, method, path, status, ref, ua = m.groups()
        try:
            when = datetime.strptime(ts, "%d/%b/%Y:%H:%M:%S %z").astimezone(JST)
        except ValueError:
            continue
        if when.date() != day or method != "GET" or BOT.search(ua):
            continue
        path = path.split("?")[0]
        if path == "/hero.jpg" and status in ("200", "206", "304"):
            human.add(ip)
            continue
        if path.startswith("/go/") and status == "200":
            # 人がリンクを押すと、押したページ（bookselect.jp）が参照元に残る。無いものは巡回プログラムの直接の読み込み。
            if urlparse(ref).netloc.lower().removeprefix("www.") != "bookselect.jp":
                continue
            taps.setdefault(ip, []).append((when, path[4:].strip("/")))
            continue
        if status != "200" or ASSET.search(path):
            continue
        src = source_of(ref)
        if src != "直接・その他":
            human.add(ip)
        pages_ev.append((ip, path, src))
        times.append(when)
    auto = _automated(pages_ev, times) & human
    auto_views = sum(1 for ip, _, _ in pages_ev if ip in auto)
    human -= auto
    clicks = _count_clicks(taps, human)
    came_from: dict[str, str] = {}   # 1人につき1つ。その日の最初の、サイト外の流入元
    sources: Counter = Counter()
    pages: Counter = Counter()
    views = 0
    for ip, path, src in pages_ev:
        if ip not in human:
            continue
        views += 1
        if came_from.get(ip, "直接・その他") == "直接・その他":
            came_from[ip] = src
        pages[path] += 1
        sources[src] += 1
    return {"views": views, "visitors": len(came_from), "sources": sources, "pages": pages, "clicks": clicks,
            "visitor_sources": Counter(came_from.values()), "raw_views": len(pages_ev),
            "auto_visitors": len(auto), "auto_views": auto_views}


def report_text(s: dict, day: date, titles: dict | None = None) -> str:
    titles = titles or {}
    out = [f"BOOK SELECT アクセス報告（{day.month}/{day.day}）",
           f"訪問者 約{s['visitors']}人、ページの表示 {s['views']}回"]
    if s.get("auto_views"):
        out.append(f"（自動の巡回とみられる {s['auto_visitors']}件・{s['auto_views']}回は除いています）")
    if s["sources"]:
        out.append("流入元: " + "、".join(f"{k} {v}" for k, v in s["sources"].most_common(5)))
    if s["clicks"]:
        out.append("楽天ブックスへのクリック（本ごと）:")
        out += [f"・{titles.get(k, k)} {v}回" for k, v in s["clicks"].most_common(8)]
    elif s["views"]:
        out.append("楽天ブックスへのクリックは、本ごとの計測を準備中です。")
    if not s["views"]:
        out.append("訪問の記録はありませんでした。")
    return "\n".join(out)


def should_send(state_file: Path, today: date, hour: int, at_hour: int = 8) -> bool:
    if hour < at_hour:
        return False
    done = state_file.read_text().strip() if state_file.exists() else ""
    if done == today.isoformat():
        return False
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(today.isoformat())
    return True


def build_report(log_dir: Path, today: date, titles: dict | None = None) -> str:
    day = today - timedelta(days=1)
    return report_text(summarize(read_lines(log_dir), day), day, titles)
