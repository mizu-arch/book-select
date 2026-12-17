"""選ばれた本から、公開用の静的ページ(index.html)を作る。

見た目は試作と同じ（白ベース・落ち着いた青緑）。各本には「なぜ載せたか」の根拠を必ず付ける。
広告表記（アフィリエイト広告を含む）は常に表示する。
"""
from __future__ import annotations
import html
import urllib.parse
from datetime import date

CSS = """
:root{--bg:#fff;--ink:#1f2a30;--sub:#667379;--line:#e1e7e9;--rose:#3f6f78;--rose-d:#2c565e;--rose-l:#eaf1f2;--sand:#f3f4f2;--r:18px}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:"Noto Sans JP",system-ui,sans-serif;line-height:1.75;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
.hd{border-bottom:1px solid var(--line)}.hd-in{max-width:1080px;margin:0 auto;padding:14px 20px}
.logo{font-weight:900;letter-spacing:.14em;font-size:17px}.logo small{display:block;font-weight:400;letter-spacing:.06em;font-size:10px;color:var(--sub);margin-top:-2px}
main{max-width:1080px;margin:0 auto;padding:0 20px 60px}
.page-t{margin:36px 0 6px;font-size:clamp(24px,4.6vw,34px);font-weight:900;letter-spacing:.03em}
.page-t small{display:block;font-size:11px;letter-spacing:.22em;color:var(--rose);font-weight:500;margin-bottom:4px}
.lead{color:var(--sub);font-size:14px;margin:0 0 22px;max-width:36em}
.trend{display:grid;gap:18px}
.tr{display:grid;grid-template-columns:120px 1fr;gap:20px;padding:20px;border:1px solid var(--line);border-radius:var(--r)}
.cover{width:120px;aspect-ratio:2/3;border-radius:6px;object-fit:cover;box-shadow:0 8px 18px rgba(30,60,70,.14);background:var(--rose-l)}
.ph{display:flex;align-items:center;justify-content:center;font-weight:900;font-size:34px;color:var(--rose-d)}
.rank{font-size:11px;letter-spacing:.18em;color:var(--rose);font-weight:700}
.tr h3{margin:4px 0 0;font-size:18px;font-weight:900;line-height:1.5}.au{color:var(--sub);font-size:12.5px}
.tr p{margin:8px 0;font-size:13.5px}
.why{margin:10px 0 12px;padding:10px 14px;background:var(--rose-l);border-radius:12px;font-size:12px;color:var(--rose-d)}
.why b{display:block;margin-bottom:2px}.why ul{margin:0;padding-left:1.2em}.why a{text-decoration:underline}
.shop{display:inline-block;padding:8px 22px;border-radius:999px;background:var(--rose-d);color:#fff;font-size:13px;font-weight:700}
.note{margin-top:26px;font-size:12px;color:var(--sub);background:var(--sand);border-radius:14px;padding:14px 18px}
@media (max-width:560px){.tr{grid-template-columns:92px 1fr;gap:14px;padding:14px}.cover{width:92px}.tr h3{font-size:16px}}
"""


def _safe_url(u: str) -> str:
    return u if u.startswith(("https://", "http://")) else ""


def rakuten_link(isbn: str, affiliate_id: str = "") -> str:
    """楽天ブックスの検索ページ。アフィリエイトIDがあれば、成果が付く形に包む。"""
    target = f"https://books.rakuten.co.jp/search?sitem={urllib.parse.quote(isbn)}&g=000"
    if not affiliate_id:
        return target
    return (f"https://hb.afl.rakuten.co.jp/hgc/{urllib.parse.quote(affiliate_id)}/"
            f"?pc={urllib.parse.quote(target, safe='')}")


def _evidence_li(line: str) -> str:
    text, sep, url = line.rpartition(": http")
    if sep and _safe_url("http" + url):
        return f'<li><a href="{html.escape("http" + url)}" rel="noopener nofollow">{html.escape(text)}</a></li>'
    return f"<li>{html.escape(line)}</li>"


CF_JS = ("function cf(i){var f=i.dataset.fb;if(f){i.dataset.fb='';i.src=f;}"
         "else{var d=document.createElement('div');d.className='cover ph';d.textContent=i.dataset.ph;i.replaceWith(d)}}")


def _card(b: dict, affiliate_id: str) -> str:
    t = html.escape(b["title"])
    cover = _safe_url(b.get("cover", ""))
    isbn = "".join(c for c in b.get("isbn", "") if c.isdigit())
    fb = ""
    if not cover and isbn:
        # 書影が無いときは Google Books → 国立国会図書館 の順に試し、どちらも無ければ頭文字の表示にする
        cover = f"https://books.google.com/books/content?vid=ISBN{isbn}&printsec=frontcover&img=1&zoom=1"
        fb = f"https://ndlsearch.ndl.go.jp/thumbnail/{isbn}.jpg"
    ph = html.escape(b["title"][:1])
    img = (f'<img class="cover" src="{html.escape(cover)}" alt="{t}の表紙" loading="lazy" data-ph="{ph}" data-fb="{html.escape(fb)}" '
           f'onerror="cf(this)" onload="if(this.naturalWidth<60)cf(this)">'
           if cover else f'<div class="cover ph" role="img" aria-label="{t}">{ph}</div>')
    desc = f'<p>{html.escape(b["description"][:140])}</p>' if b.get("description") else ""
    why = "".join(_evidence_li(e) for e in b.get("evidence", []))
    sub = " / ".join(x for x in (b.get("author", ""), b.get("publisher", "")) if x)
    link = html.escape(rakuten_link(b["isbn"], affiliate_id))
    return (f'<article class="tr">{img}<div><div class="rank">No.{int(b.get("rank", 0))}</div>'
            f'<h3>{t}</h3><div class="au">{html.escape(sub)}</div>{desc}'
            f'<div class="why"><b>なぜ今、この本か</b><ul>{why}</ul></div>'
            f'<a class="shop" href="{link}" rel="noopener sponsored nofollow">楽天ブックスで見る</a></div></article>')


def render_site(picks: list[dict], today: date, affiliate_id: str = "") -> str:
    cards = "".join(_card(b, affiliate_id) for b in picks) or '<p class="lead">本日の掲載はありません。</p>'
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>BOOK SELECT｜今、話題の本</title>
<meta name="description" content="テレビ・新聞・出版社の発表などで取り上げられた本を、根拠つきで紹介します。">
<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-N5S6PR9T"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());</script>
<link rel="canonical" href="https://bookselect.jp/">
<meta property="og:type" content="website"><meta property="og:site_name" content="BOOK SELECT">
<meta property="og:title" content="BOOK SELECT｜今、話題の本"><meta property="og:url" content="https://bookselect.jp/">
<meta property="og:description" content="テレビ・新聞・出版社の発表などで取り上げられた本を、根拠つきで紹介します。">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700;900&display=swap" rel="stylesheet">
<style>{CSS}</style>
<script>{CF_JS}</script></head><body>
<header class="hd"><div class="hd-in"><div class="logo">BOOK SELECT<small>話題の本を、根拠とともに</small></div></div></header>
<main><h1 class="page-t"><small>TREND</small>今、話題の本</h1>
<p class="lead">メディアで取り上げられた本を、出典を確かめてから載せています。更新: {today.isoformat()}</p>
<div class="trend">{cards}</div>
<p class="note">当サイトはアフィリエイト広告（楽天ブックス）を含みます。掲載の根拠は各本に表示した出典をご覧ください。</p>
</main></body></html>
"""


def robots_txt() -> str:
    return "User-agent: *\nAllow: /\n\nSitemap: https://bookselect.jp/sitemap.xml\n"


def sitemap_xml(today: date) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f'<url><loc>https://bookselect.jp/</loc><lastmod>{today.isoformat()}</lastmod>'
            '<changefreq>daily</changefreq></url></urlset>\n')
