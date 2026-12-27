"""毎日の実行: 集める→確かめる→選ぶ。試運転では候補の記録だけ行い、公開はしない。

使い方: python -m pipeline.run_daily --config config/feeds.json --data data [--today YYYY-MM-DD]
"""
from __future__ import annotations
import argparse
from datetime import datetime
import json
import os
import subprocess
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from . import openbd
from .bookmeter import collect_bookmeter
from .bookbang import collect_bookbang
from .choose import choose
from .collect import BOOK_HINTS, MEDIA_KEYWORDS, collect
from . import archive, feature, monthly, render, weekly
from .render import archive_page, book_page, go_page, render_site, robots_txt, sitemap_xml
from . import access_report, blurb, covers, dashboard, facts, rakuten, sales, sns_stats, social
from .resolve import ndl_resolver, resolve_candidates
from .verify import verify


def run(feeds: dict[str, str], data_dir: Path, today: date, fetch=openbd.default_fetch,
        extra: list | None = None, resolver=None, stamp: str = "", cover_get=covers._get,
        env: dict | None = None) -> dict:
    extra = extra or []
    candidates = collect(feeds, today, MEDIA_KEYWORDS, BOOK_HINTS) + extra
    if resolver:
        candidates = resolve_candidates(candidates, resolver)
    isbns = {c.isbn for c in candidates if c.isbn}
    books = openbd.lookup(isbns, fetch) if isbns else {}
    verified = [verify(c, books, today) for c in candidates]
    pub_file = data_dir / "published.json"
    published = set(json.loads(pub_file.read_text())) if pub_file.exists() else set()
    picks = choose(verified, published, today)
    for b in picks:   # 白紙の書影を避ける（書影が取れた本は上書きしない）
        if not b.get("cover") and b.get("isbn"):
            b["cover"] = covers.resolve_cover(b["isbn"], cover_get)
    bm_file = data_dir / "bookmeter-details.json"
    bm = json.loads(bm_file.read_text()) if bm_file.exists() else {}
    for b in picks:   # 読書メーターの本のページから取ったあらすじ・登録数・ページ数
        d = bm.get(b.get("isbn", ""))
        if d:
            b["bookmeter"] = {k: d[k] for k in ("registrations", "pages", "binding")}
            if not b.get("description") and d.get("summary"):
                b["description"] = d["summary"]
    if env is not None and picks:   # あらすじ・評価（楽天）と、今日の一冊のひとこと紹介
        rakuten.enrich(picks, env, data_dir / "rakuten-cache.json", today)
        blurb.add_blurb(picks[0], env, data_dir / "blurbs.json")

    out = data_dir / today.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    suffix = f"-{stamp}" if stamp else ""   # 1日に何度も動かすので、実行ごとに別名で残す
    (out / f"candidates{suffix}.json").write_text(
        json.dumps([asdict(c) for c in candidates], ensure_ascii=False, indent=1))
    (out / f"verified{suffix}.json").write_text(json.dumps(
        [{"isbn": v.book.isbn if v.book else None, "ok": v.ok, "reason": v.reason,
          "source_url": v.candidate.source_url} for v in verified], ensure_ascii=False, indent=1))
    (out / f"picks{suffix}.json").write_text(json.dumps(picks, ensure_ascii=False, indent=1))

    by_source: dict[str, list[int]] = {}
    rejected: dict[str, int] = {}
    for v in verified:
        row = by_source.setdefault(v.candidate.source, [0, 0])
        row[0] += 1
        row[1] += 1 if v.ok else 0
        if not v.ok:
            rejected[v.reason or "不明"] = rejected.get(v.reason or "不明", 0) + 1
    summary = {"date": today.isoformat(), "stamp": stamp, "candidates": len(candidates),
               "verified_ok": sum(v.ok for v in verified), "picked": len(picks),
               "feeds": len(feeds) + (1 if extra else 0),
               "by_source": {k: {"candidates": c, "ok": o} for k, (c, o) in by_source.items()},
               "rejected": rejected}
    with (data_dir / "log.jsonl").open("a") as f:
        f.write(json.dumps(summary, ensure_ascii=False) + "\n")
    return summary


def load_feeds(config: Path, fetch=openbd.default_fetch, failures: list | None = None) -> dict[str, str]:
    feeds: dict[str, str] = {}
    for f in json.loads(config.read_text()).get("feeds", []):
        try:
            feeds[f["name"]] = fetch(f["url"])
        except Exception as e:  # 1つの収集元が落ちても続ける
            print(f"収集元の取得に失敗: {f.get('name')}: {e}", file=sys.stderr)
            if failures is not None:
                failures.append(f.get("name", "?"))
    return feeds


def daily_report_text(picks: list[dict], today: date, summary: dict | None = None) -> str:
    lines = [f"BOOK SELECT {today.isoformat()} の掲載 {len(picks)}冊", "https://bookselect.jp"]
    for i, b in enumerate(picks, 1):
        who = f"（{b['author']}）" if b.get("author") else ""
        lines.append(f"{i}. {b['title']}{who}")
    if picks:
        pubs: dict[str, int] = {}
        for b in picks:
            k = b.get("publisher") or "出版社不明"
            pubs[k] = pubs.get(k, 0) + 1
        lines.append("出版社: " + "、".join(f"{k}{n}" for k, n in sorted(pubs.items(), key=lambda x: -x[1])))
    if summary and summary.get("by_source"):
        lines.append("集めた候補（確認できた数/集めた数）: " + "、".join(
            f"{k} {v['ok']}/{v['candidates']}" for k, v in summary["by_source"].items()))
        if summary.get("rejected"):
            lines.append("確認できなかった理由: " + "、".join(
                f"{k} {n}件" for k, n in sorted(summary["rejected"].items(), key=lambda x: -x[1])[:3]))
    return "\n".join(lines)


def should_send_report(state_file: Path, today: date, hour: int, at_hour: int = 8) -> bool:
    """朝の指定時刻を過ぎていて、今日まだ送っていなければ True。送ったことを記録する。"""
    if hour < at_hour:
        return False
    sent = state_file.read_text().strip() if state_file.exists() else ""
    if sent == today.isoformat():
        return False
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(today.isoformat())
    return True


def new_failures(names: list[str], state_file: Path, today: date) -> list[str]:
    """同じ収集元の失敗は1日1回だけ知らせる。今日まだ知らせていない名前を返し、記録する。"""
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    fresh = [n for n in names if state.get(n) != today.isoformat()]
    for n in fresh:
        state[n] = today.isoformat()
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(state, ensure_ascii=False))
    return fresh


def write_go_pages(site: Path, isbns: set[str], affiliate_id: str) -> None:
    """楽天への中継ページを書く。過去に載せた本も毎回書き直し、IDの変更とリンク切れに備える。"""
    for isbn in isbns:
        (site / "go" / isbn).mkdir(parents=True, exist_ok=True)
        (site / "go" / isbn / "index.html").write_text(go_page(isbn, affiliate_id))


PRIVATE_DIR = Path("/var/www/bookselect-private/d")   # 公開フォルダの外。nginxのパスワード認証つきでだけ配信する


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=Path("config/feeds.json"))
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--site", type=Path, default=None, help="指定すると公開用ページを書き出す（試運転では指定しない）")
    ap.add_argument("--site-config", type=Path, default=Path("config/site.json"))
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    a = ap.parse_args()
    bm_details: dict = {}
    extra = collect_bookmeter(openbd.default_fetch, a.today, details=bm_details)
    if bm_details:   # あらすじ・登録数など。毎時の実行で使えるよう残す
        a.data.mkdir(parents=True, exist_ok=True)
        (a.data / "bookmeter-details.json").write_text(json.dumps(bm_details, ensure_ascii=False))
    extra += collect_bookbang(openbd.default_fetch, a.today, a.data / "bookbang.json")
    failures: list[str] = []
    s = run(load_feeds(a.config, failures=failures), a.data, a.today, extra=extra,
          resolver=ndl_resolver(openbd.default_fetch),
          stamp=datetime.now().strftime("%H%M"), env=dict(os.environ))
    if a.site:
        picks_file = a.data / a.today.isoformat() / f"picks-{s['stamp']}.json"
        site_cfg = json.loads(a.site_config.read_text()) if a.site_config.exists() else {}
        aff_id = site_cfg.get("rakuten_affiliate_id", "")
        render.SITE_VERIFICATION = site_cfg.get("google_site_verification", "")
        features = feature.load(a.site_config.parent / "features.json")
        history = archive.load_history(a.data)
        render.SIDEBAR_FEATURES = features   # どのページにも出すサイドバー（特集・月ごとのまとめ）
        render.SIDEBAR_MONTHS = list(monthly.by_month(history))
        try:   # 本のページの題名と紹介文に入れる事実（失敗しても、無しでページを作る）
            render.BOOK_FACTS = facts.merge(facts.load(a.site_config.parent / "book_facts.json"), facts.prize_facts(features))
            render.BOOK_LABELS = facts.labels(set(history), a.data / "labels.json")
        except Exception as e:
            print("book facts failed:", e)
        a.site.mkdir(parents=True, exist_ok=True)
        (a.site / "index.html").write_text(
            render_site(json.loads(picks_file.read_text()), a.today, aff_id, features))
        for name in ("og.png", "hero.jpg"):
            # 素材は /opt/book-select/assets か、GitHubの取り込み先（常に最新）から探す
            for base in (Path(__file__).resolve().parent.parent / "assets", Path("/opt/book-select-repo/assets")):
                if (base / name).exists():
                    (a.site / name).write_bytes((base / name).read_bytes())
                    break
        picked = ("".join(c for c in b.get("isbn", "") if c.isdigit()) for b in json.loads(picks_file.read_text()))
        write_go_pages(a.site, {i for i in picked if i} | set(history), aff_id)
        for isbn, b in history.items():   # 本ごとの永続ページ（過去に載せた本も残す）
            (a.site / "book" / isbn).mkdir(parents=True, exist_ok=True)
            (a.site / "book" / isbn / "index.html").write_text(book_page(b, aff_id))
        (a.site / "archive").mkdir(parents=True, exist_ok=True)
        (a.site / "archive" / "index.html").write_text(archive_page(archive.by_day(history)))
        (a.site / "robots.txt").write_text(robots_txt())
        try:   # 特集の失敗で毎日のページ作りを止めない
            feature.write(a.site, features, aff_id)
        except Exception as e:
            print("feature pages failed:", e)
            features = []
        try:   # 月ごとのまとめ（失敗しても毎日のページ作りは止めない）
            months = monthly.write(a.site, history, aff_id)
        except Exception as e:
            print("monthly pages failed:", e)
            months = []
        (a.site / "sitemap.xml").write_text(sitemap_xml(a.today, history, features, months))
    s["feed_failures"] = failures
    fresh = new_failures(failures, a.data / "feed_alert.json", a.today)
    if fresh:
        notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
        subprocess.run(["sh", str(notify), "BOOK SELECT: 取得できなかった情報源があります（" + "、".join(fresh) + "）。URLを見直します"],
                       check=False, timeout=60)
    picks_path = a.data / a.today.isoformat() / f"picks-{s['stamp']}.json"
    if picks_path.exists() and should_send_report(a.data / "report_sent.txt", a.today,
                                                  datetime.now(ZoneInfo("Asia/Tokyo")).hour):
        text = daily_report_text(json.loads(picks_path.read_text()), a.today, s).replace('"', "'")
        notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
        subprocess.run(["sh", str(notify), text], check=False, timeout=60)
    now_jst = datetime.now(ZoneInfo("Asia/Tokyo"))
    log_dir = Path("/var/log/nginx")
    if log_dir.exists() and access_report.should_send(a.data / "access_report_sent.txt", a.today, now_jst.hour):
        try:
            text = access_report.build_report(log_dir, a.today).replace('"', "'")
            notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
            subprocess.run(["sh", str(notify), text], check=False, timeout=60)
        except Exception as e:   # 報告の失敗で本体の処理を止めない
            print("access report failed:", e)
    if log_dir.exists() and weekly.should_run(a.data / "weekly_sent.txt", now_jst.date(), now_jst.hour):
        try:
            titles = {k: v["title"] for k, v in archive.load_history(a.data).items()}
            specials = {f["slug"]: f["title"] for f in feature.load(a.site_config.parent / "features.json")}
            text = weekly.run(log_dir, a.data, now_jst.date(), titles, a.site_config.parent / "goals.json",
                              specials).replace('"', "'")
            notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
            subprocess.run(["sh", str(notify), text], check=False, timeout=60)
        except Exception as e:   # 週報の失敗で本体の処理を止めない
            print("weekly report failed:", e)
    if now_jst.hour >= 8:
        # Threads APIは閲覧数の取得のみ。拒否されても通知はせず記録だけ残す（毎時の通知が溜まるため）。
        err = sns_stats.update(a.data, dict(os.environ), a.today)
        if err:
            print("sns_stats:", err)
    try:   # 楽天アフィリエイトの成果CSV（毎朝Chromeで保存）をダッシュボード用に取り込む
        first = not (a.data / "sales.json").exists()
        n = sales.update(a.data)
        if n:
            print("sales: imported", n, "days")
            if first:
                notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
                subprocess.run(["sh", str(notify), f"BOOK SELECT: 楽天アフィリエイトの成果の取り込みを始めました（{n}日分）。ダッシュボードの「販売実績と売上」に表示されます。"],
                               check=False, timeout=60)
    except Exception as e:
        print("sales import failed:", e)
    if a.site and log_dir.exists():
        try:
            created = dashboard.build(log_dir, a.data, PRIVATE_DIR, now_jst.date(), now_jst.strftime("%m/%d %H:%M"),
                                      a.site_config.parent / "goals.json")
            if created:
                notify = Path(__file__).resolve().parent.parent / "deploy" / "notify.sh"
                subprocess.run(["sh", str(notify), "BOOK SELECT ダッシュボードを作りました。パスワードを設定すると https://bookselect.jp/d/ で見られます（設定するまでは誰にも見えません）"],
                               check=False, timeout=60)
        except Exception as e:
            print("dashboard failed:", e)
    # Threadsの投稿は、毎朝の定期実行（Chromeから@bookselect_jpで投稿）が担当する。APIでは投稿しない。
    print(json.dumps(s, ensure_ascii=False))
    return 0 if s["feeds"] else 1   # 収集元が1つも取れなければ異常（通知の対象）


if __name__ == "__main__":
    raise SystemExit(main())
