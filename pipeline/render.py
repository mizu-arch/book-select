"""選ばれた本から、公開用の静的ページ(index.html)を作る。

見た目は試作と同じ（白ベース・落ち着いた青緑）。各本には「なぜ載せたか」の根拠を必ず付ける。
広告表記（アフィリエイト広告を含む）は常に表示する。
"""
from __future__ import annotations
import html
import re
import unicodedata
import urllib.parse
from datetime import date

from .icons import icon, sprite

CSS = """
:root{--paper:#fdfcfa;--ink:#3a352f;--sub:#7d766c;--line:#eee8df;--wash:#f8f5ef;--berry:#c05073;--berry-d:#a33f5e}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:"Noto Sans JP",system-ui,sans-serif;line-height:1.8;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration:none}
a:focus-visible,summary:focus-visible{outline:3px solid var(--berry);outline-offset:3px;border-radius:4px}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
.ban{position:relative;margin:14px 0 34px;border-radius:28px;overflow:hidden;color:#fff;padding:clamp(22px,4vw,40px) clamp(22px,5vw,56px) clamp(30px,6vw,64px);min-height:clamp(260px,42vw,420px);display:flex;flex-direction:column;justify-content:space-between;background:linear-gradient(100deg,rgba(18,10,8,.78),rgba(18,10,8,.4) 65%,rgba(18,10,8,.25)),url(/hero.jpg) center 40%/cover #3a2c26}
.logo{display:inline-flex;align-items:center;gap:7px;font-family:Jost,"Noto Sans JP",sans-serif;font-size:clamp(20px,3.4vw,28px);letter-spacing:.03em;line-height:1;color:#fff}
.logo b{background:#d9253f;font-weight:600;padding:.1em .2em .1em .25em}.logo span{font-weight:300}
.hero-t{margin:28px 0 8px;font-family:"Noto Sans JP",sans-serif;font-weight:900;font-size:clamp(30px,6.4vw,64px);line-height:1.2;letter-spacing:.02em;text-shadow:0 3px 18px rgba(0,0,0,.45)}
.hero-t span{display:inline-block}
.hero-s{margin:0;color:#fff;opacity:.92;font-size:14.5px;max-width:34em}
.today{display:grid;grid-template-columns:minmax(180px,300px) 1fr;gap:clamp(20px,5vw,56px);align-items:center;background:var(--wash);border-radius:28px;padding:clamp(22px,4.5vw,52px)}
.today .cover{width:100%;box-shadow:0 22px 40px rgba(42,32,54,.28)}
.stamp{display:inline-flex;align-items:center;gap:5px;background:var(--berry);color:#fff;font-size:13px;font-weight:700;padding:3px 14px;border-radius:999px}
.today h2{margin:12px 0 4px;font-family:"Noto Sans JP",sans-serif;font-weight:800;font-size:clamp(26px,4.6vw,42px);line-height:1.35}
.au{color:var(--sub);font-size:13.5px}
.quote{margin:18px 0;padding-left:16px;border-left:4px solid var(--berry);font-size:15px}
.quote small{display:block;color:var(--sub);font-size:12px}
.shop{display:inline-flex;align-items:center;gap:7px;white-space:nowrap;padding:10px 26px;border-radius:999px;background:var(--berry);color:#fff;font-size:14px;font-weight:700}
.shop:hover{background:var(--berry-d)}
.sec-t{margin:56px 0 18px;font-family:"Noto Sans JP",sans-serif;font-weight:800;font-size:clamp(20px,3.4vw,26px)}
.sec-t.has-ic{display:flex;align-items:center;gap:10px;line-height:1.4}.sec-t .ic{color:var(--berry)}
.shelf{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:34px 22px}
.bk{display:flex;flex-direction:column}
.bk .cover{width:100%;box-shadow:0 12px 22px rgba(42,32,54,.2)}
.bk .shelf-line{height:6px;margin:0 -6px 12px;background:linear-gradient(var(--line),var(--paper));border-radius:0 0 4px 4px}
.bk h3{margin:0;font-family:"Noto Sans JP",sans-serif;font-weight:700;font-size:16.5px;line-height:1.5}
.badge{display:inline-flex;align-items:center;gap:5px;line-height:1.5;align-self:flex-start;margin:0 0 8px;font-size:11.5px;font-weight:700;color:var(--berry-d);background:var(--wash);padding:3px 10px;border-radius:999px}
.bk details{margin:8px 0 12px;font-size:12px;color:var(--sub)}
.bk summary{cursor:pointer;color:var(--ink);font-weight:500}
.bk ul{margin:6px 0 0;padding-left:1.2em}.bk a.src{text-decoration:underline}
.bk .shop{margin-top:auto;align-self:flex-start;padding:7px 20px;font-size:13px}
.cover{display:block;aspect-ratio:2/3;object-fit:cover;border-radius:4px;background:var(--wash)}
.ph{display:flex;align-items:center;justify-content:center;font-family:"Noto Sans JP",sans-serif;font-weight:800;font-size:44px;color:var(--berry-d)}
.how{margin:56px 0 0;font-size:12px;color:var(--sub)}
.ic{width:1.25em;height:1.25em;flex:none;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round;vertical-align:-.25em}
.nav{display:flex;flex-wrap:wrap;gap:4px 20px;align-items:center;margin:12px 0 10px;font-size:13px}.nav a{display:inline-flex;align-items:center;gap:6px;color:var(--sub);padding:4px 0}.nav a:hover{color:var(--berry-d)}.nav .ic{color:var(--berry)}
.bookpage{display:grid;grid-template-columns:minmax(160px,280px) 1fr;gap:clamp(20px,5vw,48px);margin:14px 0 24px}
.bookpage h1{margin:0 0 4px;font-family:"Noto Sans JP",sans-serif;font-weight:800;font-size:clamp(24px,4.4vw,38px);line-height:1.35}
.bookpage .cover{width:100%;box-shadow:0 18px 34px rgba(42,32,54,.25)}
.day{margin:28px 0 8px;font-weight:800;font-size:17px}.alist{margin:0;padding-left:1.2em}.alist li{margin:4px 0}.alist a{text-decoration:underline}
li.row{display:flex;gap:12px;align-items:center;list-style:none;padding:10px 0;border-bottom:1px solid var(--line)}
.row-cover{flex:none;width:46px}.row-cover .cover{width:46px;box-shadow:0 4px 10px rgba(42,32,54,.18)}.row-cover .ph{font-size:17px;aspect-ratio:2/3}
.row-text{font-size:14px;line-height:1.6}.row-text .au{color:var(--sub);font-size:12.5px}
.bk h3 a,.today h2 a{color:inherit}
.foot{margin:40px 0 28px;padding-top:16px;border-top:1px solid var(--line);font-size:12px;color:var(--sub)}
.meta{margin:4px 0 0;font-size:12.5px;color:var(--sub)}.meta .star{color:#c98a12;letter-spacing:.05em}
.blurb{margin:16px 0 0;font-size:clamp(16px,2.2vw,19px);font-weight:700;line-height:1.6}
.syn{margin:12px 0 0;font-size:14px;line-height:1.85}.bk .syn{margin:8px 0 0;font-size:12.5px;line-height:1.7;color:var(--ink)}
.more{color:var(--berry-d);text-decoration:underline;font-size:12.5px;white-space:nowrap}
.note{margin:6px 0 40px;font-size:12px;color:var(--sub)}
@media (max-width:620px){.bookpage{grid-template-columns:110px 1fr;gap:16px}.today{grid-template-columns:110px minmax(0,1fr);gap:16px;border-radius:20px}.today .cover{box-shadow:0 10px 20px rgba(42,32,54,.25)}.today{align-items:start}.today .syn{font-size:13.5px;display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}.today .blurb{font-size:15px}.shelf{grid-template-columns:repeat(2,minmax(0,1fr));gap:26px 14px}.bk .shop{padding:7px 12px;font-size:12px;gap:5px}.today .shop{padding:10px 15px;font-size:13px}.bk .badge{font-size:11px;padding:3px 8px}.bk .badge .ic{display:none}}
@media (prefers-reduced-motion:no-preference){.shop{transition:background .15s}}
.promo-chips{margin-top:16px;display:flex;gap:9px;flex-wrap:wrap}
.promo-chip{display:inline-flex;align-items:center;gap:6px;max-width:100%;background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.4);color:#fff;font-size:12.5px;font-weight:700;padding:7px 15px 7px 13px;border-radius:999px}
.promo-chip:hover{background:rgba(255,255,255,.3)}
.promo-chip b{font-weight:400;opacity:.8;margin-right:1px}
.feat-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px;margin-top:18px}
.feat-card{display:grid;grid-template-columns:auto 1fr;gap:0 14px;align-content:start;background:var(--wash);border-radius:18px;padding:20px}
.feat-card:hover h3,.side-list a:hover .t{color:var(--berry-d)}
.feat-card .tile{grid-row:span 3}
.tile{display:flex;align-items:center;justify-content:center;flex:none;width:44px;height:44px;border-radius:12px;background:#fff;color:var(--berry)}
.tile .ic{width:23px;height:23px}
.kind{display:block;font-size:11.5px;font-weight:700;color:var(--berry-d);line-height:1.5}
.feat-card h3{margin:1px 0 6px;font-size:16px;font-weight:800;line-height:1.5}
.feat-card p{margin:0;font-size:12.5px;color:var(--sub);line-height:1.7}
.layout{display:block}
.side{margin:48px 0 0;font-size:13.5px}
.side-box{background:var(--wash);border-radius:20px;padding:18px 20px;margin:0 0 16px}
.side-box h2{display:flex;align-items:center;gap:8px;margin:0 0 8px;font-size:15.5px;font-weight:800;line-height:1.4}
.side-box h2 .ic{color:var(--berry);width:20px;height:20px}
.side-list{margin:0;padding:0;list-style:none}
.side-list li{border-bottom:1px solid var(--line)}.side-list li:last-child{border-bottom:0}
.side-list a,.side-list .fact{display:flex;align-items:center;gap:12px;padding:10px 0;line-height:1.5}
.side-list .t{flex:1;min-width:0}
.side-list .tile{width:38px;height:38px;border-radius:10px}.side-list .tile .ic{width:20px;height:20px}
.side-list .fact{font-size:12.5px;color:var(--sub)}.side-list .fact b{display:block;color:var(--ink);font-size:13.5px}
.side-more:hover{color:var(--berry-d);text-decoration:underline}
.side-more{display:inline-flex;align-items:center;gap:3px;margin-top:8px;font-size:12.5px;font-weight:700;color:var(--berry-d)}
.side-stamp{display:inline-flex;align-items:center;justify-content:center;width:54px;height:54px;flex:none;margin:-6px 0 -6px auto;border:2px solid #d9253f;border-radius:50%;color:#d9253f;font-size:11px;font-weight:900;line-height:1.15;text-align:center;transform:rotate(-8deg)}
@media (max-width:959px){.layout:has(.feat-grid) .side-feat{display:none}}
@media (min-width:960px){.layout{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:48px;align-items:start}.side{margin:0;position:sticky;top:var(--side-top,20px)}.layout .today{grid-template-columns:minmax(160px,240px) 1fr}.layout main>.sec-t:first-child,.layout main>.nav+.sec-t{margin-top:20px}}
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


_EVID = re.compile(r"(.+?)(?:「(.+)」)?で(?:話題で)?言及（(\d{4})-(\d{2})-(\d{2})(?:・(\d+)位)?）$")


def _friendly(text: str) -> str:
    """『◯◯「見出し」で言及（2026-12-19）』のような内部向けの書き方を、読む人の言葉にする。
    誰が・どの番組や記事で紹介したかが分かるよう、記事の見出しをそのまま見せる。"""
    m = _EVID.match(text)
    if not m:
        return text
    src, head, rank = m.group(1), m.group(2), m.group(6)
    md = f"{int(m.group(4))}月{int(m.group(5))}日"
    if src.startswith("読書メーター"):
        place = f"「話題の本」{rank}位" if rank else "「話題の本」"
        return f"読書メーターの{place}（{md}時点）"
    if head and head.startswith("評者 "):   # 書評：誰が書いたか
        return f"{src}で、{head[3:]}が紹介（{md}）"
    if head:
        return f"{src}「{head}」（{md}）"
    return f"{src}で取り上げられました（{md}）"


def _evidence_li(line: str) -> str:
    if line.startswith("書誌データで確認"):
        return ""   # 実在の確認は裏側の手続きなので、読む人には見せない
    text, sep, url = line.rpartition(": http")
    text = _friendly(text) if sep else _friendly(line)
    if sep and _safe_url("http" + url):
        return f'<li><a href="{html.escape("http" + url)}" rel="noopener nofollow">{html.escape(text)}</a></li>'
    return f"<li>{html.escape(text)}</li>"


CF_JS = ("function cf(i){var f=i.dataset.fb;if(f){var a=f.split('|');i.dataset.fb=a.slice(1).join('|');i.src=a[0];}"
         "else{var d=document.createElement('div');d.className='cover ph';d.textContent=i.dataset.ph;i.replaceWith(d)}}")

# サイドバーが画面より長いときは、下の端まで見えてから止まるようにする（短いときは上から20pxで止まる）
SIDE_JS = ("(function(){var s=document.querySelector('.side');function f(){s.style.setProperty('--side-top',"
           "Math.min(20,innerHeight-s.offsetHeight-20)+'px')}f();addEventListener('resize',f);addEventListener('load',f)})()")


def _cover(b: dict) -> str:
    t = html.escape(b["title"])
    cover = _safe_url(b.get("cover", ""))
    isbn = "".join(c for c in b.get("isbn", "") if c.isdigit())
    fb = ""
    if not cover and isbn:
        # 書影が無いときは Amazon → Google Books → 国立国会図書館 の順に試し、どれも無ければ頭文字の表示にする。
        # （Google Booksは、書影が無い本に「真っ白な小さい画像」を返すので、最後の手段にとどめる）
        from .covers import amazon_url, google_url, ndl_url
        if amazon_url(isbn):
            cover, fb = amazon_url(isbn), google_url(isbn) + "|" + ndl_url(isbn)
        else:
            cover, fb = google_url(isbn), ndl_url(isbn)
    ph = html.escape(b["title"][:1])
    if cover:
        return (f'<img class="cover" src="{html.escape(cover)}" alt="{t}の表紙" loading="lazy" data-ph="{ph}" data-fb="{html.escape(fb)}" '
                f'onerror="cf(this)" onload="if(this.naturalWidth<60)cf(this)">')
    return f'<div class="cover ph" role="img" aria-label="{t}">{ph}</div>'


def _source_name(b: dict) -> str:
    """最初の出典から『◯◯で話題』の見出しを作る。"""
    ev = [e for e in b.get("evidence") or [] if not e.startswith("書誌データ")]
    # 新聞・テレビ・出版社の発表など、読書メーター以外で取り上げられていれば、そちらを先に見せる
    ev.sort(key=lambda e: e.startswith("読書メーター"))
    m = _EVID.match((ev or [""])[0].rpartition(": http")[0] or (ev or [""])[0])
    if not m:
        return "話題の一冊"
    src = m.group(1)
    if src.startswith("読書メーター"):
        return f"読書メーター「話題の本」{m.group(6)}位" if m.group(6) else "読書メーターで話題"
    return f"{src}で紹介"


def clean_title(t: str) -> str:
    """図書館式の書名『ファイア・ドーム = THE FiRE DOME. 上』を、店頭の表記『ファイア・ドーム 上』に近づける。"""
    t = re.sub(r"\s=\s.*?(?=\.\s|\s:\s|$)", "", t)     # 「 = 英語の書名」を外す
    t = re.sub(r"\.\s+(?=\S+$)", " ", t)                 # 「. 上」「. 1」の巻数
    return t.replace(" : ", " ").strip()


def _display(b: dict) -> dict:
    """表示用に、書名・著者・出版社の表記をそろえた写しを作る（元のデータは変えない）。"""
    d = dict(b)
    d["title"] = clean_title(b.get("title", ""))
    d["publisher"] = unicodedata.normalize("NFKC", b.get("publisher", ""))
    return d


def _author(a: str) -> str:
    """『小川,洋子,1962-』のような書誌データの形を『小川洋子』に整える。"""
    a = re.sub(r",?\s*\d{4}-(\d{4})?", "", a).replace("／", "")
    return a.replace(",", "") if re.search(r"[぀-ヿ一-鿿]", a) else a.replace(",", ", ")


def _sub(b: dict) -> str:
    return " / ".join(x for x in (_author(b.get("author", "")), b.get("publisher", "")) if x)


def _shop(b: dict, affiliate_id: str, label: str = "楽天ブックスで見る") -> str:
    isbn = "".join(c for c in b["isbn"] if c.isdigit())
    link = f"/go/{isbn}/" if isbn else html.escape(rakuten_link(b["isbn"], affiliate_id))
    return f'<a class="shop" href="{link}" rel="noopener sponsored nofollow">{icon("cart")}{label}</a>'


def _isbn(b: dict) -> str:
    return "".join(c for c in b.get("isbn", "") if c.isdigit())


def _title_link(b: dict) -> str:
    t = html.escape(b["title"])
    isbn = _isbn(b)
    return f'<a href="/book/{isbn}/">{t}</a>' if isbn else t


def _short(text: str, n: int) -> str:
    """あらすじをn文字で切る。文の切れ目があればそこで止め、途中なら「…」を付ける。"""
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    end = max(cut.rfind("。"), cut.rfind("！"), cut.rfind("？"))
    return cut[:end + 1] if end >= n * 0.5 else cut.rstrip("、。 ") + "…"


def _stars(avg: float) -> str:
    full = int(avg + 0.5)
    return "★" * full + "☆" * (5 - full)


def _month(sales_date: str) -> str:
    """『2026年11月27日頃』→『2026年11月』。形が違えばそのまま返す。"""
    m = re.match(r"(\d{4})年(\d{1,2})月", sales_date or "")
    return f"{m.group(1)}年{int(m.group(2))}月" if m else re.sub(r"(頃|以降)$", "", sales_date or "")


def _meta(b: dict, short: bool = False) -> str:
    """判型・発売月・読者の評価を1行で。楽天のデータが無ければ出さない。short は一覧の小さいカード用。"""
    r = b.get("rakuten") or {}
    m = b.get("bookmeter") or {}
    parts = []
    if r.get("size") or m.get("binding"):
        parts.append(html.escape(r.get("size") or m["binding"]))
    if r.get("sales_date"):
        parts.append(html.escape(_month(r["sales_date"])) + "発売")
    if r.get("review_count", 0) >= 3 and r.get("review_average"):
        n = f'{r["review_count"]:,}'
        tail = f"（{n}件）" if short else f"（楽天ブックスのレビュー{n}件）"
        parts.append(f'<span class="star" aria-hidden="true">{_stars(r["review_average"])}</span> '
                     f'{r["review_average"]:.1f}{tail}')
    if m.get("pages") and not short:
        parts.append(f'{m["pages"]}ページ')
    if m.get("registrations", 0) >= 100:
        parts.append(f'読書メーター登録{m["registrations"]:,}人' if not short else f'登録{m["registrations"]:,}人')
    return f'<p class="meta">{" ｜ ".join(parts)}</p>' if parts else ""


def _badge(b: dict) -> str:
    """どこで話題かの小さな見出し。読者の声なら吹き出し、新聞・雑誌などの紹介なら新聞のアイコン。"""
    name = _source_name(b)
    mark = "chat" if name.startswith("読書メーター") else "news"
    return f'<span class="badge">{icon(mark)}{html.escape(name)}</span>'


def heading(name: str, text: str, tag: str = "h2", style: str = "") -> str:
    """アイコン付きの見出し。"""
    st = f' style="{style}"' if style else ""
    return f'<{tag} class="sec-t has-ic"{st}>{icon(name)}{html.escape(text)}</{tag}>'


_NAV = {"home": ("/", "home", "BOOK SELECT トップ"), "special": ("/special/", "feature", "特集"),
        "month": ("/month/", "months", "月ごとのまとめ"), "archive": ("/archive/", "history", "過去の掲載")}


def nav(*keys: str) -> str:
    """ページ上部の案内リンク。"""
    links = "".join(f'<a href="{url}">{icon(ic)}{label}</a>' for url, ic, label in (_NAV[k] for k in keys))
    return f'<nav class="nav">{links}</nav>'


def _hero(b: dict, affiliate_id: str) -> str:
    t = html.escape(b["title"])
    why = "".join(_evidence_li(e) for e in b.get("evidence", []))
    blurb = f'<p class="blurb">{html.escape(b["blurb"])}</p>' if b.get("blurb") else ""
    desc = ""
    if b.get("description"):
        more = f'<a class="more" href="/book/{_isbn(b)}/">あらすじを全部読む</a>' if _isbn(b) and len(b["description"]) > 160 else ""
        desc = f'<p class="syn">{html.escape(_short(b["description"], 160))}</p>{more}'
    return (f'<section class="today">{_cover(b)}<div><span class="stamp">{icon("bookmark")}今日の一冊</span>'
            f'<h2>{_title_link(b)}</h2><div class="au">{html.escape(_sub(b))}</div>{_meta(b)}{blurb}{desc}'
            f'<div class="quote">{html.escape(_source_name(b))}<small>どこで話題になっているかは、下のリンクから元の記事で確かめられます</small>'
            f'<ul class="srcs" style="margin:6px 0 0;padding-left:1.2em;font-size:12.5px">{why}</ul></div>'
            f'{_shop(b, affiliate_id)}</div></section>')


def _card(b: dict, affiliate_id: str) -> str:
    t = html.escape(b["title"])
    why = "".join(_evidence_li(e) for e in b.get("evidence", []))
    return (f'<article class="bk">{_cover(b)}<div class="shelf-line"></div>'
            f'{_badge(b)}'
            f'<h3>{_title_link(b)}</h3><div class="au">{html.escape(_sub(b))}</div>{_meta(b, short=True)}'
            + (f'<p class="syn">{html.escape(_short(b["description"], 70))}</p>' if b.get("description") else "")
            + f'<details><summary>どこで話題？</summary><ul>{why}</ul></details>'
            f'{_shop(b, affiliate_id)}</article>')


FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='10' fill='%23d9253f'/%3E"
           "%3Cpath transform='translate(1.8 -1)' fill='%23fff' fill-rule='evenodd' d='M16 11H33A10.5 10.5 0 0 1 33 32A11.5 11.5 0 0 1 33 55H16ZM24 18V27H32A4.5 4.5 0 0 0 32 18ZM24 37V48H33A5.5 5.5 0 0 0 33 37Z'/%3E%3C/svg%3E")

OPERATOR = "運営：ビーイングマーキュリー株式会社　連絡先：bs@beingmercury.co.jp"


def _footer() -> str:
    return (f'<p class="foot">{html.escape(OPERATOR)}<br>'
            "当サイトはアフィリエイト広告（楽天ブックス）を含みます。</p>")


# Google Search Console の所有確認コード（config/site.json の google_site_verification）。run_daily が設定する。複数のアカウントで確認するときはリストにする。
SITE_VERIFICATION = ""


# サイドバー（PC幅では本文の右、スマホでは本文の下）に出す、回遊用のリンク。run_daily が設定する。
SIDEBAR_FEATURES: list[dict] = []   # 特集（config/features.json）
SIDEBAR_MONTHS: list[str] = []      # 月ごとのまとめがある月（'2026-12' の形、新しい順）


def _month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"


def _tile(name: str) -> str:
    return f'<span class="tile">{icon(name)}</span>'


def _side_link(url: str, mark: str, text: str, kind: str = "") -> str:
    k = f'<span class="kind">{html.escape(kind)}</span>' if kind else ""
    return f'<li><a href="{html.escape(url)}">{_tile(mark)}<span class="t">{k}{html.escape(text)}</span></a></li>'


def _sidebar() -> str:
    boxes = []
    if SIDEBAR_FEATURES:
        items = "".join(_side_link(f'/special/{f["slug"]}/', _feature_icon(f), f["title"], TAGS.get(f["slug"], "特集"))
                        for f in SIDEBAR_FEATURES[:8])
        boxes.append(f'<section class="side-box side-feat"><h2>{icon("feature")}特集</h2><ul class="side-list">{items}</ul>'
                     f'<a class="side-more" href="/special/">特集をすべて見る{icon("next")}</a></section>')
    months = "".join(_side_link(f"/month/{ym}/", "calendar", f"{_month_label(ym)}に話題になった本") for ym in SIDEBAR_MONTHS[:3])
    boxes.append(f'<section class="side-box"><h2>{icon("book")}話題の本をさかのぼる</h2><ul class="side-list">{months}'
                 + _side_link("/month/", "months", "月ごとのまとめ")
                 + _side_link("/archive/", "history", "過去の掲載（日ごと）") + '</ul></section>')
    facts = "".join(f'<li><div class="fact">{_tile(mark)}<span class="t"><b>{head}</b>{text}</span></div></li>' for mark, head, text in (
        ("news", "話題の本を毎日集める", "新聞・雑誌の書評、読書メーター、ニュースなどから"),
        ("check", "実在する本だけを載せる", "書誌データで1冊ずつ確認"),
        ("link", "話題になった根拠を示す", "どこで取り上げられたか、出典も紹介")))
    boxes.append(f'<section class="side-box"><h2>このサイトについて<span class="side-stamp">毎日<br>8冊</span></h2>'
                 f'<ul class="side-list">{facts}</ul>'
                 f'<a class="side-more" href="/">今日の本を見る{icon("next")}</a></section>')
    return f'<aside class="side" aria-label="サイト内の案内">{"".join(boxes)}</aside>'


def _page(title: str, desc: str, canonical: str, body: str, og_title: str = "", top: str = "") -> str:
    t, d = html.escape(title), html.escape(desc)
    codes = [SITE_VERIFICATION] if isinstance(SITE_VERIFICATION, str) else SITE_VERIFICATION
    verify = "".join(f'<meta name="google-site-verification" content="{html.escape(c)}">\n' for c in codes if c)
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{t}</title>
<meta name="description" content="{d}">
{verify}
<script async src="https://www.googletagmanager.com/gtm.js?id=GTM-N5S6PR9T"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());</script>
<link rel="canonical" href="{html.escape(canonical)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="BOOK SELECT">
<meta property="og:title" content="{html.escape(og_title or title)}"><meta property="og:url" content="{html.escape(canonical)}">
<meta property="og:image" content="https://bookselect.jp/og.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:image" content="https://bookselect.jp/og.png">
<meta property="og:description" content="{d}">
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700;900&family=Jost:wght@300;600&display=swap" rel="stylesheet">
<link rel="icon" href="{FAVICON}">
<style>{CSS}</style>
<script>{CF_JS}</script></head><body>{sprite()}<div class="wrap">
{top}<div class="layout">{body}
{_sidebar()}</div>
{_footer()}
</div><script>{SIDE_JS}</script></body></html>
"""


# ホームの一等地（写真の上）に出す特集。無い場合は特集リストの先頭から選ぶ。短い呼びかけの文を添える。
PROMO_CHIPS = [("akutagawa-naoki-176", "pen", "今読むべき候補作"), ("book-ranking-2026", "trophy", "今年いちばん売れた本")]


def _hero_promo(features: list[dict] | None) -> str:
    """トップのバナー写真の上に出す、特集への小さな案内（スクロールしなくても必ず目に入る場所）。"""
    if not features:
        return ""
    by_slug = {f["slug"]: f for f in features}
    def announced(f: dict) -> bool:   # 芥川賞・直木賞の結果が入ったら、「候補作」の呼びかけをやめる
        return f["slug"].startswith("akutagawa-naoki-") and any(
            it.get("winner") or it.get("none") for g in f.get("groups", []) if "前回" not in g.get("name", "") for it in g.get("items", []))
    chosen = [(by_slug[s], mark, "受賞作の発表" if announced(by_slug[s]) else label) for s, mark, label in PROMO_CHIPS if s in by_slug]
    for f in features:   # 決め打ちの2件が無ければ、先頭から2件を出す
        if len(chosen) >= 2:
            break
        if f not in [c[0] for c in chosen]:
            chosen.append((f, _feature_icon(f), "特集"))
    chips = "".join(
        f'<a class="promo-chip" href="/special/{html.escape(f["slug"])}/" title="{html.escape(f["title"])}">{icon(mark)}{html.escape(label)}{icon("next")}</a>'
        for f, mark, label in chosen[:2])
    return f'<div class="promo-chips">{chips}</div>' if chips else ""


TAGS = {"akutagawa-naoki-176": "文学賞", "akutagawa-naoki-history": "文学賞", "honya-taisho-2027": "文学賞",
        "honya-taisho-history": "文学賞", "book-ranking-2026": "ランキング", "gensaku-2027": "映像化原作",
        "fukkan-2026": "復刊・重版"}
FEATURE_ICONS = {"honya-taisho-2027": "store", "honya-taisho-history": "store"}   # 書店員が選ぶ賞なので、お店
TAG_ICONS = {"文学賞": "pen", "ランキング": "trophy", "映像化原作": "film", "復刊・重版": "book"}


def _feature_icon(f: dict) -> str:
    """特集のアイコン。決めていない新しい特集は、種類から選び、それも無ければ本棚にする。"""
    return FEATURE_ICONS.get(f["slug"]) or TAG_ICONS.get(TAGS.get(f["slug"], ""), "feature")


def _specials(features: list[dict] | None) -> str:
    if not features:
        return ""
    def card(url: str, mark: str, kind: str, title: str, text: str) -> str:
        return (f'<a class="feat-card" href="{html.escape(url)}">{_tile(mark)}<span class="kind">{html.escape(kind)}</span>'
                f'<h3>{html.escape(title)}</h3><p>{html.escape(text)}</p></a>')
    cards = "".join(card(f'/special/{f["slug"]}/', _feature_icon(f), TAGS.get(f["slug"], "特集"), f["title"], _short(f.get("lead", ""), 60))
                    for f in features)
    cards += card("/month/", "months", "自動更新", "月ごとの話題の本", "この1か月でよく取り上げられた本を、月ごとにまとめています。")
    return f'{heading("feature", "特集")}<div class="feat-grid">{cards}</div>'


# トップの見出し。一文字ずつ (文字, 大きさ, 上下のずれ, 傾き) を変えて、弾んでいるように見せる。大きさとずれは em。
HEADLINE = [
    [("み", .8, -.04, -5), ("ん", .66, .05, 4), ("な", .78, -.08, -3), ("が", .62, .03, 3), ("夢", 1.4, 0, -4),
     ("中", 1.22, -.03, 4), ("の", .66, 0, 0), ("本", 1.4, 0, -3), ("、", .8, 0, 0)],
    [("の", 1.05, 0, -5), ("ぞ", .8, .05, 4), ("い", .98, -.06, -4), ("て", .76, .05, 4), ("み", 1.0, -.05, -3),
     ("な", .78, .04, 4), ("い", 1.0, -.03, -3), ("？", 1.45, 0, 10)],
]


def _headline() -> str:
    def letter(c: str, size: float, dy: float, deg: float) -> str:
        margin = ";margin:0 -.12em" if c == "？" else ""   # 全角の「？」は左右の余白が広いので詰める
        return f'<span style="font-size:{size}em;transform:translateY({dy}em) rotate({deg}deg){margin}">{c}</span>'
    text = "".join(c for line in HEADLINE for c, *_ in line)
    lines = "<br>".join("".join(letter(*x) for x in line) for line in HEADLINE)
    return f'<h1 class="hero-t" aria-label="{text}">{lines}</h1>'


def render_site(picks: list[dict], today: date, affiliate_id: str = "", features: list[dict] | None = None) -> str:
    picks = [_display(b) for b in picks]
    if picks:
        top = _hero(picks[0], affiliate_id)
        rest = "".join(_card(b, affiliate_id) for b in picks[1:])
        more = f'{heading("book", f"ほかの{len(picks) - 1}冊")}<div class="shelf">{rest}</div>' if rest else ""
        body = top + more
    else:
        body = '<p class="hero-s">本日の掲載はありません。</p>'
    top = f"""{nav("special", "month", "archive")}<section class="ban"><div class="logo" role="img" aria-label="BOOK SELECT"><b>BOOK</b><span>SELECT</span></div><div>{_headline()}
<p class="hero-s">いま読者やメディアが話題にしている本を、毎日8冊。ページをめくる前の「ちょっと気になる」に出会えます。更新: {today.isoformat()}</p>{_hero_promo(features)}</div></section>"""
    main = f"""<main>
{body}
{_specials(features)}
<p class="how">選び方について: 新聞・雑誌の書評（Book Bang）、読書メーター、PR TIMES、新聞やNHKのニュースなどで話題の本を集め、書誌データで実在を確認したものだけを載せています。<a href="/archive/" style="text-decoration:underline">過去の掲載を見る</a></p>
<p class="note">トップの写真: Unsplash</p>
</main>"""
    return _page("BOOK SELECT｜みんなが夢中の本、のぞいてみない？",
                 "いま読者やメディアが話題にしている本を毎日8冊。ページをめくる前の「ちょっと気になる」に出会えます。",
                 "https://bookselect.jp/", main, top=top)


# 本ごとの受賞・映像化などの事実と、レーベル名（isbn → …）。run_daily が facts.py で用意して設定する。
BOOK_FACTS: dict[str, dict] = {}
BOOK_LABELS: dict[str, str] = {}
SYNOPSIS_MIN = 100   # これより短い紹介は宣伝文だけのことが多いので、題名で「あらすじ」とは書かない


def _first_author(raw: str) -> str:
    """題名に入れる著者名。訳者などが並ぶときは先頭の1人だけにする。"""
    people = (raw or "").split()
    if not people:
        return ""
    if not any(re.search(r"[,／]", p) for p in people) and len(people) == 2 and all(len(p) <= 3 for p in people):
        return _author("".join(people))   # 『夏目 漱石』のように姓と名が分かれている
    first = re.sub(r"／(著|作|文|編|訳|絵|原作|監修).*$", "", people[0])   # 『三浦／しをん』の／は姓と名の区切り
    first = re.sub(r",?\d{4}-(\d{4})?$", "", first)
    if "," in first and not re.search(r"[぀-ヿ一-鿿]", first):   # 『Keyes,Daniel』→『Daniel Keyes』
        family, given = first.split(",")[:2]
        return f"{given} {family}".strip()
    return _author(first)


def _book_title(title: str, author: str, form: str, words: list[str], has_synopsis: bool) -> str:
    """検索される言葉（書名・著者・文庫・あらすじ・受賞・映像化）を、確かめられたものだけ題名に入れる。"""
    head = f"『{title}』{author}" + (f"（{form}）" if form else "")
    head += "のあらすじ" if has_synopsis else ""
    tail = "・".join(words) or ("話題の理由" if has_synopsis else "話題の理由と本の情報")
    return f"{head}｜{tail}｜BOOK SELECT"


def _intro(title: str, who: str, form: str, publisher: str, facts: list[dict]) -> str:
    """紹介文。書誌データと、出典を確かめた事実だけで組み立てる。"""
    made = "、".join(x for x in (form, publisher if publisher != form else "") if x)
    first = f"『{title}』は、{who}の本です" if who else f"『{title}』の情報です"
    text = first + (f"（{made}）。" if made else "。") + "".join(f.get("text", "") for f in facts)
    srcs: list[str] = []
    for f in facts:
        for name, url in f.get("sources", []):
            a = f'<a href="{html.escape(url)}" rel="noopener{"" if url.startswith("https://bookselect.jp/") else " nofollow"}" style="text-decoration:underline">{html.escape(name)}</a>'
            if _safe_url(url) and a not in srcs:
                srcs.append(a)
    return (f'<p class="syn">{html.escape(text)}</p>'
            + (f'<p class="meta">出典: {"、".join(srcs)}</p>' if srcs else ""))


def book_page(b: dict, affiliate_id: str = "") -> str:
    """本ごとのページ。話題になった根拠（出典と日付）を残す。検索から直接入る入口になる。"""
    from .facts import form as book_form
    b = _display(b)
    isbn = _isbn(b)
    title = b["title"]
    known = BOOK_FACTS.get(isbn) or {}
    facts = known.get("facts") or []
    if known.get("author"):
        b["author"] = known["author"]
    form = book_form(b, BOOK_LABELS.get(isbn, ""))
    who = _first_author(b.get("author", ""))
    why = "".join(_evidence_li(e) for e in b.get("evidence", []))
    blurb = f'<p class="blurb">{html.escape(b["blurb"])}</p>' if b.get("blurb") else ""
    has_text = bool((b.get("description") or "").strip())
    has_synopsis = has_text and len(b["description"]) >= SYNOPSIS_MIN and known.get("synopsis", True)
    desc = (f'<p class="syn">{html.escape(_short(b["description"], 600))}</p>'
            '<p class="meta">あらすじは出版社による内容紹介です（読書メーター・楽天ブックスより）</p>') if has_text else ""
    when = ""
    if b.get("days"):
        when = (f'<p class="au">BOOK SELECTで話題として取り上げた日: {html.escape(b["days"][0])}'
                + (f"（最後に掲載: {html.escape(b['days'][-1])}）" if b["days"][-1] != b["days"][0] else "") + "</p>")
    sub = _sub(b)
    intro = _intro(title, who, form, b.get("publisher", ""), facts)
    body = (f'<main>{nav("home", "archive")}'
            f'<section class="bookpage">{_cover(b)}<div>{_badge(b)}'
            f'<h1>{html.escape(title)}</h1><div class="au">{html.escape(sub)}</div>{_meta(b)}{blurb}{intro}{desc}{when}'
            f'<div class="quote">なぜ話題なのか<small>下のリンクから元の記事で確かめられます</small>'
            f'<ul style="margin:6px 0 0;padding-left:1.2em;font-size:12.5px">{why}</ul></div>'
            f'{_shop(b, affiliate_id)}</div></section></main>')
    inside = "／".join(x for x in (who, form or b.get("publisher", "")) if x)
    d = (f"『{title}』" + (f"（{inside}）" if inside else "")
         + ("のあらすじと、話題になっている理由を出典つきで紹介。" if has_synopsis else "が話題になっている理由を、出典つきで紹介。")
         + "".join(f.get("text", "") for f in facts))
    words = [f["word"] for f in facts if f.get("word")]
    out = _page(_book_title(title, who, form, words, has_synopsis), d, f"https://bookselect.jp/book/{isbn}/", body)
    return out.replace("</head>", _book_jsonld(b, isbn) + "</head>", 1)


def _book_jsonld(b: dict, isbn: str) -> str:
    """検索エンジン向けに、このページが1冊の本の紹介であることを伝える（schema.org の Book）。"""
    import json
    data = {"@context": "https://schema.org", "@type": "Book", "name": b["title"],
            "url": f"https://bookselect.jp/book/{isbn}/"}
    if isbn:
        data["isbn"] = isbn
    if b.get("author"):
        data["author"] = {"@type": "Person", "name": _author(b["author"])}
    if b.get("publisher"):
        data["publisher"] = {"@type": "Organization", "name": b["publisher"]}
    if b.get("description"):
        data["description"] = _short(b["description"], 160)
    return ('<script type="application/ld+json">'
            + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>")


def archive_page(days: dict[str, list[dict]]) -> str:
    """掲載した日ごとの一覧（新しい日が先）。"""
    parts = []
    for day, books in days.items():
        items = "".join(
            f'<li><a href="/book/{_isbn(b)}/">{html.escape(clean_title(b["title"]))}</a>'
            f'<span class="au">　{html.escape(_sub(b))}</span></li>' for b in books)
        parts.append(f'<h2 class="day">{html.escape(day)}</h2><ul class="alist">{items}</ul>')
    body = (f'<main>{nav("home", "month", "special")}'
            f'{heading("history", "過去の掲載", "h1", "margin-top:20px")}'
            f'{"".join(parts) or "<p>まだ掲載はありません。</p>"}</main>')
    return _page("過去の掲載｜BOOK SELECT", "BOOK SELECTがこれまでに取り上げた、話題の本の一覧です。",
                 "https://bookselect.jp/archive/", body)


def go_page(isbn: str, affiliate_id: str = "") -> str:
    """楽天ブックスへ移る中継ページ。アクセス記録に残るので、本ごとのクリックを数えられる。"""
    url = html.escape(rakuten_link(isbn, affiliate_id))
    return ('<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow">'
            f'<meta http-equiv="refresh" content="0;url={url}"><title>楽天ブックスへ移動します</title></head>'
            f'<body><p><a href="{url}" rel="sponsored nofollow">楽天ブックスへ移動します</a></p>'
            f'<script>location.replace("{url}")</script></body></html>')


def robots_txt() -> str:
    return "User-agent: *\nAllow: /\nDisallow: /go/\n\nSitemap: https://bookselect.jp/sitemap.xml\n"


def sitemap_xml(today: date, books: dict[str, dict] | None = None, features: list[dict] | None = None,
                months: list[str] | None = None) -> str:
    urls = [("https://bookselect.jp/", today.isoformat(), "daily"),
            ("https://bookselect.jp/archive/", today.isoformat(), "daily")]
    if features:
        urls.append(("https://bookselect.jp/special/", max(f.get("updated", "") for f in features) or today.isoformat(), "weekly"))
        for f in features:
            urls.append((f"https://bookselect.jp/special/{f['slug']}/", f.get("updated") or today.isoformat(), "weekly"))
    if months:
        urls.append(("https://bookselect.jp/month/", today.isoformat(), "daily"))
        for i, ym in enumerate(months):   # 今月は毎日変わる、過去の月は動かない
            urls.append((f"https://bookselect.jp/month/{ym}/", today.isoformat() if i == 0 else f"{ym}-28", "daily" if i == 0 else "monthly"))
    for isbn, b in sorted((books or {}).items()):
        urls.append((f"https://bookselect.jp/book/{isbn}/", (b.get("last") or today.isoformat()), "monthly"))
    rows = "".join(f"<url><loc>{u}</loc><lastmod>{m}</lastmod><changefreq>{c}</changefreq></url>" for u, m, c in urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + rows + '</urlset>\n')
