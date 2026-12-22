"""毎週日曜の夜に、1週間の成果（訪問者・楽天ブックスへのクリック・流入元・選書の数）をまとめる。

人手は要らない。結果は data/weekly/<日付>.txt に残し、Googleチャットへ通知する。
訪問者が少ないうちは、選び方の良し悪しは判定しない（数字が少なすぎるため）。
"""
from __future__ import annotations
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from . import access_report, dashboard, goals

MIN_VISITORS_TO_JUDGE = 100   # 1週間の訪問者がこれ未満なら、選び方の効果は判定しない


def should_run(state_file: Path, today: date, hour: int, at_hour: int = 20) -> bool:
    """日曜の20時以降に、週1回だけ。"""
    if today.weekday() != 6 or hour < at_hour:
        return False
    done = state_file.read_text().strip() if state_file.exists() else ""
    if done == today.isoformat():
        return False
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(today.isoformat())
    return True


def _log_stats(data_dir: Path, start: date, end: date) -> dict:
    f = data_dir / "log.jsonl"
    rows = []
    if f.exists():
        for ln in f.read_text().splitlines():
            try:
                r = json.loads(ln)
                if start.isoformat() <= r.get("date", "") <= end.isoformat():
                    rows.append(r)
            except ValueError:
                continue
    return {"runs": len(rows), "max_candidates": max((r.get("candidates", 0) for r in rows), default=0),
            "max_picked": max((r.get("picked", 0) for r in rows), default=0)}


def build(lines: list[str], data_dir: Path, today: date, titles: dict | None = None,
          goal: dict | None = None, specials: dict | None = None) -> str:
    titles = titles or {}
    days = [today - timedelta(days=i) for i in range(7, 0, -1)]   # 途中の今日は入れず、昨日までの7日間
    visitors = views = 0
    sources: Counter = Counter()
    clicks: Counter = Counter()
    book_pages = 0
    for d in days:
        s = access_report.summarize(lines, d)
        visitors += s["visitors"]
        views += s["views"]
        sources.update(s["sources"])
        clicks.update(s["clicks"])
        book_pages += sum(v for p, v in s["pages"].items() if p.startswith("/book/"))
    total_clicks = sum(clicks.values())
    lg = _log_stats(data_dir, days[0], days[-1])
    out = [f"BOOK SELECT 週のふりかえり（{days[0].month}/{days[0].day}〜{days[-1].month}/{days[-1].day}）",
           f"訪問者（日ごとの合計）{visitors}人、表示 {views}回（うち本ごとのページ {book_pages}回）",
           f"楽天ブックスへのクリック {total_clicks}回"
           + (f"（訪問者あたり {total_clicks / visitors:.0%}）" if visitors else "")]
    if goal:
        out += goals.lines(goals.progress(data_dir, goal, today))
        out += goals.change_lines(data_dir, today, titles, specials or {})
        out.append("■ 本と選書")
    elif sources:
        out.append("流入元: " + "、".join(f"{k} {v}" for k, v in sources.most_common(5)))
    if clicks:
        out.append("クリックが多かった本:")
        out += [f"・{titles.get(k, k)} {v}回" for k, v in clicks.most_common(5)]
    out.append(f"選書: 実行{lg['runs']}回、候補の最大{lg['max_candidates']}件、掲載の最大{lg['max_picked']}冊")
    if visitors < MIN_VISITORS_TO_JUDGE:
        out.append(f"来週の方針: 訪問者が週{MIN_VISITORS_TO_JUDGE}人未満のため、選び方の良し悪しは判定しません。"
                   "本ごとのページと投稿で入口を増やすことを優先します。")
    else:
        top = clicks.most_common(1)[0][0] if clicks else ""
        out.append("来週の方針: クリックが多い本の傾向（" + (titles.get(top, top) or "なし") + "）に近い本を優先して見直します。")
    if lg["max_candidates"] == 0 and lg["runs"]:
        out.append("注意: 候補が0件でした。読書メーターや国会図書館の読み取りを確認します。")
    return "\n".join(out)


def run(log_dir: Path, data_dir: Path, today: date, titles: dict | None = None,
        goals_file: Path = Path("config/goals.json"), specials: dict | None = None) -> str:
    lines = access_report.read_lines(log_dir)
    dashboard.snapshot_recent(log_dir, data_dir, today, lines)
    text = build(lines, data_dir, today, titles, goals.load(goals_file), specials)
    out = data_dir / "weekly"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{today.isoformat()}.txt").write_text(text)
    return text
