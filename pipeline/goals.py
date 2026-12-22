"""成長目標（config/goals.json）に対する進み具合と、前の週からの増減の内訳をまとめる。

数字は data/stats/<日付>.json（dashboard.snapshot が毎時残す、日ごとの集計）だけを使う。
サーバーのアクセス記録は約2週間で消えるため、月ごとの比較は記録そのものからは作れない。
訪問者は「日ごとの訪問者の合計」。同じ人が別の日に来ると、その日の分として数える。
"""
from __future__ import annotations

import json
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

SEARCH = {"Google検索", "Yahoo!検索", "Bing検索", "DuckDuckGo検索"}
SNS = {"X", "Threads", "Instagram", "Facebook"}
DIRECT = "直接・その他"
GROUPS = ("検索", "SNS", "ほかのサイト", DIRECT)
MIN_DAYS_TO_COMPARE = 7      # 比べる期間の記録がこれより少なければ、増減を出さない
MIN_CHANGE = 5               # 1週間でこの人数以上動いたものだけを、増減の内訳に出す


def load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def group_of(source: str) -> str:
    if source in SEARCH:
        return "検索"
    if source in SNS:
        return "SNS"
    return DIRECT if source == DIRECT else "ほかのサイト"


def period(data: Path, start: date, end: date) -> dict:
    """start〜end の合計。流入元ごとの人数がない古い記録の日は、内訳の計算から除く。"""
    out = {"days": 0, "visitors": 0, "clicks": 0, "split_days": 0,
           "sources": Counter(), "groups": Counter(), "pages": Counter()}
    d = start
    while d <= end:
        try:
            r = json.loads((data / "stats" / f"{d.isoformat()}.json").read_text())
        except (OSError, ValueError):
            r = None
        d += timedelta(days=1)
        if not r:
            continue
        out["days"] += 1
        out["visitors"] += r.get("visitors", 0)
        out["clicks"] += sum((r.get("clicks") or {}).values())
        out["pages"].update(r.get("pages") or {})
        if "visitor_sources" in r:
            out["split_days"] += 1
            out["sources"].update(r["visitor_sources"])
            for k, v in r["visitor_sources"].items():
                out["groups"][group_of(k)] += v
    return out


def _month(d: date) -> tuple[date, date]:
    return d.replace(day=1), d.replace(day=monthrange(d.year, d.month)[1])


def target_for(goals: dict, month: date) -> tuple[str, int]:
    """その月の訪問者の目標。まだ目標のない月は次に来る月、全部過ぎたら最後の月のものを使う。"""
    table = sorted(goals["monthly_visitors"].items())
    return next((x for x in table if x[0] >= f"{month:%Y-%m}"), table[-1])


def _ym(key: str) -> str:
    y, m = key.split("-")
    return f"{y}年{int(m)}月"


def progress(data: Path, goals: dict, today: date) -> dict:
    """目標ごとの現在地。月の最初の7日間は、終わったばかりの前の月を評価する。"""
    yesterday = today - timedelta(days=1)
    target_day = today.replace(day=1) - timedelta(days=1) if today.day <= 7 else today
    first, last = _month(target_day)
    now = period(data, first, min(last, yesterday))
    before = period(data, *_month(first - timedelta(days=1)))
    week = period(data, today - timedelta(days=7), yesterday)

    def per_day(p: dict, key: str) -> float:
        return p["groups"][key] / p["split_days"] if p["split_days"] else 0.0

    growth = None
    if min(now["split_days"], before["split_days"]) >= MIN_DAYS_TO_COMPARE and before["groups"]["検索"]:
        growth = per_day(now, "検索") / per_day(before, "検索") - 1
    people = sum(now["groups"].values())
    return {"month": first, "final": last < today, "visitors": now["visitors"], "days": now["days"],
            "pace": round(week["visitors"] / week["days"] * 30) if week["days"] else None,
            "search": now["groups"]["検索"], "search_growth": growth,
            "sns": now["groups"]["SNS"], "sns_share": now["groups"]["SNS"] / people if people else None,
            "month_target": goals["monthly_visitors"].get(f"{first:%Y-%m}") if last < today else None,
            "pace_target": target_for(goals, today), "goals": goals}


def lines(p: dict) -> list[str]:
    g = p["goals"]
    head = f"{p['month'].month}月" + ("の結果" if p["final"] else "のここまで")
    out = [f"■ 目標の進み具合（{head}・{p['days']}日分の記録）"]
    s = f"・訪問者 {p['visitors']:,}人"
    if p["month_target"]:
        ok = "達成" if p["visitors"] >= p["month_target"] else "未達"
        s += f"。目標 {p['month_target']:,}人の{p['visitors'] / p['month_target']:.0%}（{ok}）"
    out.append(s)
    key, want = p["pace_target"]
    last_key, final = max(g["monthly_visitors"].items())
    if p["pace"] is not None:
        out.append(f"・直近7日のペースは月{p['pace']:,}人。{_ym(key)}の目標 {want:,}人の{p['pace'] / want:.0%}"
                   + (f"（最終目標は{_ym(last_key)}に月{final:,}人）" if key != last_key else ""))
    s = f"・検索から {p['search']:,}人"
    if p["search_growth"] is None:
        s += "。前の月と比べられる記録がまだ足りません"
    else:
        ok = "達成" if p["search_growth"] >= g["search_growth"] else "未達"
        s += f"。1日あたりで前の月より{p['search_growth']:+.0%}（目標 {g['search_growth']:+.0%}、{ok}）"
    out.append(s)
    s = f"・SNSから {p['sns']:,}人"
    if p["sns_share"] is not None:
        ok = "達成" if p["sns_share"] >= g["sns_share"] else "未達"
        s += f"。訪問者の{p['sns_share']:.0%}（目標 {g['sns_share']:.0%}以上、{ok}）"
    out.append(s)
    return out


def page_label(path: str, titles: dict, specials: dict) -> str:
    parts = [x for x in path.split("/") if x]
    if not parts:
        return "トップページ"
    if parts[0] == "book" and len(parts) > 1:
        return f"『{titles.get(parts[1], parts[1])}』のページ"
    if parts[0] == "special":
        return f"特集「{specials.get(parts[1], parts[1])}」" if len(parts) > 1 else "特集の一覧"
    if parts[0] == "month" and len(parts) > 1:
        return f"{parts[1]} の月まとめ"
    return "過去の掲載" if parts[0] == "archive" else path


def _changes(now: Counter, before: Counter) -> list[tuple[str, int]]:
    diff = [(k, now[k] - before[k]) for k in now.keys() | before.keys()]
    return sorted((x for x in diff if abs(x[1]) >= MIN_CHANGE), key=lambda x: (-abs(x[1]), x[0]))


def change_lines(data: Path, today: date, titles: dict, specials: dict) -> list[str]:
    """昨日までの7日間と、その前の7日間の差を、流入元とページに分けて示す。"""
    now = period(data, today - timedelta(days=7), today - timedelta(days=1))
    before = period(data, today - timedelta(days=14), today - timedelta(days=8))
    out = ["■ 流入の内訳（人数）", "・" + "、".join(f"{k} {now['groups'][k]}" for k in GROUPS)]
    out.append("■ 前の週からの増減")
    if min(now["split_days"], before["split_days"]) < MIN_DAYS_TO_COMPARE:
        return out + ["・前の週の記録が7日分そろっていないため、まだ比べられません"]
    diff = now["visitors"] - before["visitors"]
    rate = f"、{diff / before['visitors']:+.0%}" if before["visitors"] else ""
    out.append(f"・訪問者 {before['visitors']}人 → {now['visitors']}人（{diff:+d}人{rate}）")
    src = _changes(now["sources"], before["sources"])[:3]
    if src:
        out.append("・動いた流入元: " + "、".join(f"{k} {v:+d}人" for k, v in src))
    pages = _changes(now["pages"], before["pages"])[:3]
    if pages:
        out.append("・動いたページ: " + "、".join(f"{page_label(k, titles, specials)} {v:+d}回" for k, v in pages))
    if not src and not pages:
        out.append(f"・{MIN_CHANGE}人以上動いた流入元やページはありません")
    threads = _threads_change(data, today)
    if threads:
        out.append(threads)
    return out


def _threads_change(data: Path, today: date) -> str:
    series = (load(data / "sns_stats.json") or {}).get("Threads") or {}
    weeks = []
    for first, last in ((14, 8), (7, 1)):
        days = [(today - timedelta(days=i)).isoformat() for i in range(first, last - 1, -1)]
        if any(d not in series for d in days):
            return ""
        weeks.append(sum(series[d] for d in days))
    return f"・Threadsの投稿が見られた回数 {weeks[0]:,}回 → {weeks[1]:,}回"
