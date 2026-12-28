"""文学賞などの特集ページ（/special/<slug>/）を config/features.json から作る。

芥川賞・直木賞・本屋大賞のように、発表の前後に検索が集まる話題をまとめておき、検索からの入口にする。
中身は人が確かめて書いた config/features.json だけを使う（自動では書き換えない）。
"""
from __future__ import annotations
import html
import json
from pathlib import Path

from .render import _cover, _feature_icon, _page, _shop, heading, nav, rakuten_link
from .icons import icon

BASE = "https://bookselect.jp"


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text()).get("features", [])


def _item(it: dict, affiliate_id: str) -> str:
    if it.get("none"):   # 受賞作なし。表紙も楽天へのボタンも出さない
        return '<article class="bk"><h3>受賞作なし</h3></article>'
    isbn = "".join(c for c in it.get("isbn", "") if c.isdigit())
    title, author = it["title"], it.get("author", "")
    # 本になっていない作品・ISBNが分からない作品は、表紙の枠を出さず文字だけにする
    cover = _cover({"title": title, "isbn": isbn}) + '<div class="shelf-line"></div>' if isbn else ""
    if isbn:
        shop = _shop({"isbn": isbn}, affiliate_id)
    elif it.get("where", "").startswith("「") and not it.get("book"):
        shop = ""   # 文芸誌に載っただけで、まだ本になっていない
    else:
        url = rakuten_link(f"{title} {author}", affiliate_id)
        shop = f'<a class="shop" href="{html.escape(url)}" rel="noopener sponsored nofollow">{icon("cart")}楽天ブックスで探す</a>'
    w = it.get("winner")
    win = f'<span class="stamp">{html.escape(w if isinstance(w, str) else "受賞")}</span> ' if w else ""
    lines = [x for x in (it.get("where", ""), it.get("book", "")) if x]
    info = "".join(f'<p class="meta">{html.escape(x)}</p>' for x in lines)
    return (f'<article class="bk">{cover}'
            f'<h3>{win}{html.escape(title)}</h3><div class="au">{html.escape(author)}</div>{info}'
            f'<div style="margin-top:12px">{shop}</div></article>')


def _row(it: dict, affiliate_id: str) -> str:
    """歴代一覧の1行（表紙・年・作品・著者・楽天で探す）の小さなリンク。"""
    y = f'<span class="au" style="display:inline-block;margin-right:.6em">{html.escape(it.get("year", ""))}</span>'
    if it.get("none"):
        return f'<li class="row">{y}受賞作なし</li>'
    note = f'<br><span class="au">{html.escape(it["note"])}</span>' if it.get("note") else ""
    isbn = "".join(c for c in it.get("isbn", "") if c.isdigit())
    title, author = it["title"], it.get("author", "")
    if isbn:
        thumb = _cover({"title": title, "isbn": isbn})
        link = f'<a class="more" href="/go/{isbn}/" rel="noopener sponsored nofollow">楽天ブックスで見る</a>'
    else:
        thumb = f'<div class="cover ph" role="img" aria-label="{html.escape(title)}">{html.escape(title[:1])}</div>'
        url = rakuten_link(f'{title} {author}', affiliate_id)
        link = f'<a class="more" href="{html.escape(url)}" rel="noopener sponsored nofollow">楽天ブックスで探す</a>'
    if it.get("store_only"):   # 決まった書店の店頭だけで売る本。楽天へは案内しない
        link = ""
    return (f'<li class="row"><span class="row-cover">{thumb}</span><span class="row-text">{y}'
            f'<b>『{html.escape(title)}』</b> {html.escape(author)}{note}{"<br>" + link if link else ""}</span></li>')


def _jsonld(f: dict) -> str:
    """検索エンジン向けに、候補作の一覧であることを伝える（ItemList）。"""
    items, n = [], 0
    for g in f.get("groups", []):
        for it in g.get("items", []):
            if it.get("none"):
                continue
            n += 1
            book = {"@type": "Book", "name": it["title"], "author": {"@type": "Person", "name": it.get("author", "")}}
            isbn = "".join(c for c in it.get("isbn", "") if c.isdigit())
            if isbn:
                book["isbn"] = isbn
            items.append({"@type": "ListItem", "position": n, "item": book})
    data = {"@context": "https://schema.org", "@type": "ItemList", "name": f["title"],
            "url": f"{BASE}/special/{f['slug']}/", "itemListElement": items}
    return ('<script type="application/ld+json">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>")


def page(f: dict, affiliate_id: str = "") -> str:
    sched = "".join(f"<li><b>{html.escape(d)}</b>　{html.escape(t)}</li>" for d, t in f.get("schedule", []))
    groups = ""
    for g in f.get("groups", []):
        about = f'<p class="syn">{html.escape(g["about"])}</p>' if g.get("about") else ""
        if g.get("style") == "list":
            rows = "".join(_row(it, affiliate_id) for it in g.get("items", []))
            groups += f'<h2 class="sec-t">{html.escape(g["name"])}</h2>{about}' + (f'<ul class="alist" style="list-style:none;padding:0">{rows}</ul>' if rows else "")
            continue
        cards = "".join(_item(it, affiliate_id) for it in g.get("items", []))
        groups += f'<h2 class="sec-t">{html.escape(g["name"])}</h2>{about}<div class="shelf" style="margin-top:18px;grid-template-columns:repeat(auto-fill,minmax(150px,1fr))">{cards}</div>'
    rel = "".join(f'<li><a href="/special/{html.escape(slug)}/">{html.escape(t)}</a></li>' for t, slug in f.get("related", []))
    if rel:
        groups += f'{heading("feature", "あわせて読みたい特集")}<ul class="alist">{rel}</ul>'
    srcs = "".join(f'<li><a href="{html.escape(u)}" rel="noopener nofollow" style="text-decoration:underline">{html.escape(t)}</a></li>'
                   for t, u in f.get("sources", []) if u.startswith("https://"))
    body = (f'<main>{nav("home", "special", "archive")}'
            f'{heading(_feature_icon(f), f["title"], "h1", "margin-top:20px;font-size:clamp(24px,4.4vw,36px)")}'
            f'<p class="syn">{html.escape(f["lead"])}</p>'
            + (f'<div class="quote">{icon("calendar")} 日程<ul style="margin:6px 0 0;padding-left:1.2em;font-size:14px">{sched}</ul>'
               f'<small>{html.escape(f.get("result_note", ""))}</small></div>' if sched else "")
            + f'{groups}'
            f'<div class="how">出典（{html.escape(f.get("updated", ""))} 確認）<ul style="margin:4px 0 0;padding-left:1.2em">{srcs}</ul></div>'
            f'</main>')
    out = _page(f'{f["title"]}｜BOOK SELECT', f["description"], f"{BASE}/special/{f['slug']}/", body)
    return out.replace("</head>", _jsonld(f) + "</head>", 1)


def index_page(features: list[dict]) -> str:
    items = "".join(f'<li><a href="/special/{html.escape(f["slug"])}/">{html.escape(f["title"])}</a>'
                    f'<span class="au">　{html.escape(f.get("updated", ""))} 更新</span></li>' for f in features)
    body = (f'<main>{nav("home", "archive")}'
            f'{heading("feature", "特集", "h1", "margin-top:20px")}<ul class="alist">{items}</ul></main>')
    return _page("特集｜BOOK SELECT", "芥川賞・直木賞・本屋大賞など、話題の文学賞の候補作と受賞作をまとめた特集ページです。",
                 f"{BASE}/special/", body)


def write(site: Path, features: list[dict], affiliate_id: str = "") -> None:
    for f in features:
        d = site / "special" / f["slug"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page(f, affiliate_id))
        for g in f.get("groups", []):   # 楽天への中継ページ（クリック数を数える）
            from .render import go_page
            for it in g.get("items", []):
                isbn = "".join(c for c in it.get("isbn", "") if c.isdigit())
                if isbn and not it.get("store_only"):
                    (site / "go" / isbn).mkdir(parents=True, exist_ok=True)
                    (site / "go" / isbn / "index.html").write_text(go_page(isbn, affiliate_id))
    if features:
        (site / "special").mkdir(parents=True, exist_ok=True)
        (site / "special" / "index.html").write_text(index_page(features))
