"""ブックセレクトの運営ダッシュボード（本人と共有相手だけが知るURLに、毎時作り直す静的ページ）。"""
from __future__ import annotations

import html
import json
from datetime import date, timedelta
from pathlib import Path

from . import access_report as ar, goals


def titles_from_picks(data: Path) -> dict:
    out: dict = {}
    for f in sorted(data.glob("*/picks-*.json")):
        try:
            for b in json.loads(f.read_text()):
                isbn = "".join(c for c in b.get("isbn", "") if c.isdigit())
                if isbn and b.get("title"):
                    out[isbn] = b["title"]
        except (OSError, ValueError):
            continue
    return out


def snapshot(log_dir: Path, data: Path, day: date, lines: list | None = None, only_if_seen: bool = False) -> dict:
    s = ar.summarize(lines if lines is not None else ar.read_lines(log_dir), day)
    if only_if_seen and not s.get("raw_views") and not s["clicks"]:
        return {}   # 記録が残っていない日は、すでに保存した数字を消さない
    d = data / "stats"
    f = d / f"{day.isoformat()}.json"
    if only_if_seen and s["raw_views"] < (goals.load(f) or {}).get("raw_views", 0):
        return {}   # 古い記録が一部消えた日は、減った数字で上書きしない（月ごとの合計が狂うため）
    rec = {"views": s["views"], "visitors": s["visitors"], "sources": dict(s["sources"]),
           "clicks": dict(s["clicks"]), "pages": dict(s["pages"]),
           "visitor_sources": dict(s["visitor_sources"]), "raw_views": s["raw_views"]}
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rec, ensure_ascii=False))
    return rec


def snapshot_recent(log_dir: Path, data: Path, today: date, lines: list | None = None) -> None:
    """記録が残っている約2週間分を集計し直す。数え方を直した分は、過去の日にも反映される。"""
    lines = lines if lines is not None else ar.read_lines(log_dir)
    for i in range(2):
        snapshot(log_dir, data, today - timedelta(days=i), lines)
    for i in range(2, 15):
        snapshot(log_dir, data, today - timedelta(days=i), lines, only_if_seen=True)


def load_history(data: Path, today: date, days: int = 30) -> list:
    out = []
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        f = data / "stats" / f"{d.isoformat()}.json"
        rec = json.loads(f.read_text()) if f.exists() else None
        out.append((d, rec))
    return out


def _bars(vals: list, labels: list, color: str = "#d9253f") -> str:
    mx = max(vals) if vals and max(vals) > 0 else 1
    w, h, gap = 22, 120, 6
    out = [f'<svg viewBox="0 0 {len(vals) * (w + gap)} {h + 22}" role="img" aria-label="日ごとの推移">']
    for i, (v, lb) in enumerate(zip(vals, labels)):
        bh = round(v / mx * h)
        x = i * (w + gap)
        out.append(f'<rect x="{x}" y="{h - bh}" width="{w}" height="{bh}" rx="3" fill="{color}"><title>{lb}: {v}</title></rect>')
        if i % 5 == 0:
            out.append(f'<text x="{x}" y="{h + 16}" font-size="10" fill="#6f6679">{lb}</text>')
    out.append("</svg>")
    return "".join(out)


def _table(rows: list, head: tuple) -> str:
    if not rows:
        return '<p class="mut">まだデータがありません。</p>'
    th = "".join(f"<th>{html.escape(h)}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{tr}</table>"


def render(history: list, titles: dict, sns: dict | None, sales: list | None, updated: str,
           goal_lines: list | None = None) -> str:
    recs = [(d, r) for d, r in history if r]
    labels = [f"{d.month}/{d.day}" for d, _ in history]
    views = [(r or {}).get("views", 0) for _, r in history]
    visitors = [(r or {}).get("visitors", 0) for _, r in history]
    clicks_n = [sum(((r or {}).get("clicks") or {}).values()) for _, r in history]
    last = recs[-1][1] if recs else {"views": 0, "visitors": 0, "clicks": {}, "sources": {}}
    y = history[-2][1] if len(history) > 1 and history[-2][1] else last
    src: dict = {}
    clk: dict = {}
    for _, r in recs:
        for k, v in (r.get("sources") or {}).items():
            src[k] = src.get(k, 0) + v
        for k, v in (r.get("clicks") or {}).items():
            clk[k] = clk.get(k, 0) + v
    src_rows = sorted(src.items(), key=lambda x: -x[1])[:8]
    clk_rows = [(titles.get(k, k), v) for k, v in sorted(clk.items(), key=lambda x: -x[1])[:10]]

    # 楽天側のクリック数（成果CSV）。サイト側の数字と大きく違えば、巡回プログラムの混入などに気づける。
    rakuten = {s["date"]: s.get("clicks", 0) for s in sales or []}
    both = [(f"{d.month}/{d.day}", sum((r.get("clicks") or {}).values()), rakuten.get(d.isoformat(), "未取得"))
            for d, r in recs[-14:][::-1]]
    both_html = ('<p class="mut">サイト側は、人が押したとみられるものだけを数えています。楽天側は楽天アフィリエイトの集計で、'
                 '毎日昼に取り込みます。</p>' + _table(both, ("日付", "サイト側", "楽天側")))

    def kpi(label: str, val: str) -> str:
        return f'<div class="k"><div class="kv">{html.escape(val)}</div><div class="kl">{html.escape(label)}</div></div>'

    if sales:
        tot_n = sum(s.get("orders", 0) for s in sales)
        tot_a = sum(s.get("amount", 0) for s in sales)
        tot_r = sum(s.get("reward", 0) for s in sales)
        sales_html = ('<div class="kp">' + kpi("成果の件数（累計）", f"{tot_n}件") + kpi("売上（累計）", f"{tot_a:,}円")
                      + kpi("報酬（累計）", f"{tot_r:,}円") + "</div>"
                      + _table([(s["date"], s.get("orders", 0), f'{s.get("amount", 0):,}円', f'{s.get("reward", 0):,}円')
                                for s in sales[-14:][::-1]], ("日付", "件数", "売上", "報酬")))
    else:
        sales_html = '<p class="mut">楽天アフィリエイトの成果は、まだ接続していません（接続後に自動で表示されます）。</p>'
    if sns:
        sns_rows = []
        for name, series in sns.items():
            for d, v in sorted(series.items())[-7:][::-1]:
                sns_rows.append((name, d, f"{v:,}"))
        sns_html = _table(sns_rows, ("SNS", "日付", "閲覧数"))
    else:
        sns_html = '<p class="mut">ThreadsとXの閲覧数は、まだ接続していません（接続後に自動で表示されます）。</p>'

    goal_html = ""
    if goal_lines:
        goal_html = (f"<h2>{html.escape(goal_lines[0].removeprefix('■ '))}</h2><div class=\"card\">"
                     + "".join(f"<p>{html.escape(x)}</p>" for x in goal_lines[1:]) + "</div>")

    css = ("body{margin:0;background:#faf8fb;color:#2a2036;font-family:'Noto Sans JP',system-ui,sans-serif;line-height:1.7}"
           ".w{max-width:960px;margin:0 auto;padding:24px 18px 60px}h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:34px 0 10px}"
           ".mut{color:#6f6679;font-size:13px}.kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}"
           ".k{background:#fff;border-radius:14px;padding:14px 16px;box-shadow:0 1px 0 #e4dcec}.kv{font-size:28px;font-weight:700;color:#d9253f}.kl{font-size:12px;color:#6f6679}"
           ".card{background:#fff;border-radius:14px;padding:16px;box-shadow:0 1px 0 #e4dcec;overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}"
           "th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #eee}th{color:#6f6679;font-weight:500}svg{width:100%;height:auto;max-height:190px}")
    return f"""<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>BOOK SELECT ダッシュボード</title>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700&display=swap" rel="stylesheet"><style>{css}</style></head><body><div class="w">
<h1>BOOK SELECT ダッシュボード</h1><p class="mut">最終更新 {html.escape(updated)}（毎時更新）</p>
{goal_html}
<h2>きのう</h2><div class="kp">{kpi("訪問者", f"{y.get('visitors', 0)}人")}{kpi("表示回数", f"{y.get('views', 0)}回")}{kpi("楽天へのクリック", f"{sum((y.get('clicks') or {}).values())}回")}</div>
<h2>訪問者の推移（30日）</h2><div class="card">{_bars(visitors, labels)}</div>
<h2>楽天ブックスへのクリックの推移</h2><div class="card">{_bars(clicks_n, labels, "#6f4a8e")}</div>
<h2>クリック数の見比べ（サイト側と楽天側）</h2><div class="card">{both_html}</div>
<h2>よくクリックされた本（30日）</h2><div class="card">{_table(clk_rows, ("本", "クリック"))}</div>
<h2>流入元（30日）</h2><div class="card">{_table(src_rows, ("流入元", "訪問"))}</div>
<h2>SNSの閲覧数</h2><div class="card">{sns_html}</div>
<h2>販売実績と売上（楽天アフィリエイト）</h2><div class="card">{sales_html}</div>
</div></body></html>"""


def build(log_dir: Path, data: Path, out_dir: Path, today: date, updated: str,
          goals_file: Path = Path("config/goals.json")) -> bool:
    """前日と当日分を集計し直して、ダッシュボードを out_dir に書き出す（公開フォルダの外）。初めて作ったらTrue。"""
    snapshot_recent(log_dir, data, today)
    g = goals.load(goals_file)

    def load(name):
        f = data / name
        try:
            return json.loads(f.read_text()) if f.exists() else None
        except ValueError:
            return None
    out_dir.mkdir(parents=True, exist_ok=True)
    page = out_dir / "index.html"
    new = not page.exists()
    page.write_text(render(load_history(data, today), titles_from_picks(data),
                           load("sns_stats.json"), load("sales.json"), updated,
                           goals.lines(goals.progress(data, g, today)) if g else None))
    return new
