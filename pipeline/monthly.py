"""月ごとのまとめページ（/month/YYYY-MM/）。その月にBOOK SELECTで取り上げた本を、掲載した日数の多い順に並べる。

毎日の掲載履歴（archive.load_history）から自動で作るので、人の手はいらない。月が進むたびにページが1つ増える。
"""
from __future__ import annotations
import html
import re
from pathlib import Path

from .render import _card, _display, _footer, _page

BASE = "https://bookselect.jp"
TOP = 20   # 1ページに載せる冊数


def by_month(books: dict[str, dict]) -> dict[str, list[tuple[int, dict]]]:
    """'2026-12' → [(その月に載った日数, 本), ...]（日数の多い順、同じなら先に載った順）。新しい月が先。"""
    months: dict[str, list[tuple[int, dict]]] = {}
    for b in books.values():
        count: dict[str, int] = {}
        for d in b.get("days", []):
            count[d[:7]] = count.get(d[:7], 0) + 1
        for ym, n in count.items():
            months.setdefault(ym, []).append((n, b))
    for ym in months:
        months[ym].sort(key=lambda x: (-x[0], min(d for d in x[1]["days"] if d.startswith(ym)), x[1].get("isbn", "")))
    return dict(sorted(months.items(), reverse=True))


def _label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"


def month_page(ym: str, ranked: list[tuple[int, dict]], affiliate_id: str = "", months: list[str] | None = None) -> str:
    label = _label(ym)
    cards = ""
    for i, (n, b) in enumerate(ranked[:TOP], 1):
        card = _card(_display(b), affiliate_id)
        # 小さな見出し（どこで話題か）を、この月の順位と掲載日数に置きかえる。どこで話題かは「どこで話題？」で見られる
        cards += re.sub(r'<span class="badge">.*?</span>', f'<span class="badge">{i}位（{n}日掲載）</span>', card, count=1)
    others = [m for m in (months or []) if m != ym]
    nav = "".join(f'<li><a href="/month/{m}/">{_label(m)}に話題になった本</a></li>' for m in others)
    body = (f'<main><nav class="nav"><a href="/">BOOK SELECT トップ</a><a href="/month/">月ごとのまとめ</a><a href="/archive/">過去の掲載</a></nav>'
            f'<h1 class="sec-t" style="margin-top:20px;font-size:clamp(24px,4.4vw,36px)">{label}に話題になった本</h1>'
            f'<p class="syn">BOOK SELECTが{label}に取り上げた本を、掲載した日数の多い順に並べました。'
            f'新聞・雑誌の書評、読書メーター、ニュースなどで、くり返し話題になった本ほど上に来ます。</p>'
            f'<div class="shelf" style="margin-top:24px">{cards or "<p>まだ掲載はありません。</p>"}</div>'
            + (f'<h2 class="sec-t">ほかの月</h2><ul class="alist">{nav}</ul>' if nav else "")
            + f'{_footer()}</main>')
    top3 = "、".join(f"『{_display(b)['title']}』" for _, b in ranked[:3])
    desc = f"{label}に新聞・雑誌の書評や読書メーターなどで話題になった本を、掲載日数の多い順に紹介。{top3}ほか。"
    return _page(f"{label}に話題になった本 ランキング｜BOOK SELECT", desc, f"{BASE}/month/{ym}/", body)


def index_page(months: dict[str, list]) -> str:
    items = "".join(f'<li><a href="/month/{ym}/">{_label(ym)}に話題になった本</a>'
                    f'<span class="au">　{len(r)}冊</span></li>' for ym, r in months.items())
    body = (f'<main><nav class="nav"><a href="/">BOOK SELECT トップ</a><a href="/archive/">過去の掲載</a></nav>'
            f'<h1 class="sec-t" style="margin-top:20px">月ごとのまとめ</h1><ul class="alist">{items}</ul>{_footer()}</main>')
    return _page("月ごとの話題の本｜BOOK SELECT", "BOOK SELECTが毎月取り上げた話題の本を、月ごとにまとめています。",
                 f"{BASE}/month/", body)


def write(site: Path, books: dict[str, dict], affiliate_id: str = "") -> list[str]:
    """月ごとのページを書き出し、作った月（新しい順）を返す。"""
    months = by_month(books)
    for ym, ranked in months.items():
        d = site / "month" / ym
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(month_page(ym, ranked, affiliate_id, list(months)))
    if months:
        (site / "month" / "index.html").write_text(index_page(months))
    return list(months)
