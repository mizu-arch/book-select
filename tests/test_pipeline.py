import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from pipeline import openbd
from pipeline.choose import choose
from pipeline.collect import collect, extract_isbns, extract_titles, isbn13_valid
from pipeline.models import BookInfo, Candidate, Verified
from pipeline.run_daily import run
from pipeline.verify import title_matches, verify

TODAY = date(2026, 12, 14)
GOOD_ISBN = "9784101010014"   # 吾輩は猫である（チェックサム正）

RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>朝番組で紹介 『吾輩は猫である』</title><link>https://example.com/a</link>
<description>ISBN 978-4-10-101001-4 が話題</description><pubDate>Sun, 13 Dec 2026 08:00:00 +0900</pubDate></item>
<item><title>書名なしの記事</title><link>https://example.com/b</link><description>本の話ではない</description></item>
</channel></rss>"""

OPENBD = [{"summary": {"isbn": GOOD_ISBN, "title": "吾輩は猫である", "publisher": "新潮社",
                       "author": "夏目 漱石", "pubdate": "200306", "cover": ""},
           "onix": {"CollateralDetail": {}}}]


def fake_fetch(url):
    return json.dumps(OPENBD)


class CollectTests(unittest.TestCase):
    def test_isbn_checksum(self):
        self.assertTrue(isbn13_valid(GOOD_ISBN))
        self.assertFalse(isbn13_valid("9784101010015"))
        self.assertFalse(isbn13_valid("123"))

    def test_extract_isbn_with_hyphens_and_rejects_bad_checksum(self):
        self.assertEqual(extract_isbns("ISBN 978-4-10-101001-4 と 978-4-10-101001-5"), [GOOD_ISBN])

    def test_extract_titles(self):
        self.assertEqual(extract_titles("『A』と『 B 』と「C」"), ["A", "B"])

    def test_collect_survives_broken_feed(self):
        cs = collect({"壊れ": "<rss><", "朝番組": RSS}, TODAY)
        self.assertTrue(any(c.isbn == GOOD_ISBN and c.mentioned_on == "2026-12-13" for c in cs))
        self.assertTrue(any(c.title == "吾輩は猫である" for c in cs))


class OpenBDTests(unittest.TestCase):
    def test_lookup_skips_unregistered(self):
        def fetch(url):
            return json.dumps([OPENBD[0], None])
        got = openbd.lookup([GOOD_ISBN, "9784000000000"], fetch)
        self.assertEqual(list(got), [GOOD_ISBN])
        self.assertEqual(got[GOOD_ISBN].cover, "")

    def test_description_taken_from_text_content(self):
        rec = {"summary": OPENBD[0]["summary"],
               "onix": {"CollateralDetail": {"TextContent": [{"TextType": "03", "Text": "あらすじ"}]}}}
        self.assertEqual(openbd.parse_record(rec).description, "あらすじ")
        self.assertIsNone(openbd.parse_record(None))


class VerifyTests(unittest.TestCase):
    books = {GOOD_ISBN: BookInfo(GOOD_ISBN, "吾輩は猫である", "夏目 漱石", "新潮社", "200306", "", "")}

    def cand(self, **kw):
        base = dict(title="", isbn=GOOD_ISBN, source="朝番組", source_url="https://example.com/a",
                    mentioned_on="2026-12-13")
        base.update(kw)
        return Candidate(**base)

    def test_ok_has_evidence(self):
        v = verify(self.cand(), self.books, TODAY)
        self.assertTrue(v.ok)
        self.assertEqual(len(v.evidence), 2)

    def test_rejections(self):
        cases = [
            (self.cand(isbn=None), "ISBN"),
            (self.cand(isbn="9784000000000"), "見つからない"),
            (self.cand(source_url=""), "出典URL"),
            (self.cand(mentioned_on="2026-11-01"), "古い"),
            (self.cand(mentioned_on="2026-12-20"), "未来"),
            (self.cand(mentioned_on="不明"), "言及日"),
            (self.cand(title="まったく別の本"), "合わない"),
        ]
        for c, word in cases:
            v = verify(c, self.books, TODAY)
            self.assertFalse(v.ok, word)
            self.assertIn(word, v.reason)

    def test_resolver_used_for_title_only(self):
        v = verify(self.cand(isbn=None, title="吾輩は猫である"), self.books, TODAY,
                   resolver=lambda t: GOOD_ISBN)
        self.assertTrue(v.ok)

    def test_title_match_ignores_punctuation_and_width(self):
        self.assertTrue(title_matches("吾輩は猫である（新潮文庫）", "吾輩は猫である"))
        self.assertFalse(title_matches("", "吾輩は猫である"))


class ChooseTests(unittest.TestCase):
    def test_ranking_dedupe_and_published(self):
        books = VerifyTests.books
        vs = [verify(Candidate("", GOOD_ISBN, s, u, "2026-12-13"), books, TODAY)
              for s, u in [("朝番組", "https://e.com/1"), ("新聞", "https://e.com/2")]]
        picks = choose(vs, set(), TODAY)
        self.assertEqual(len(picks), 1)
        self.assertEqual(picks[0]["rank"], 1)
        self.assertEqual(picks[0]["media"], ["新聞", "朝番組"])
        self.assertEqual(choose(vs, {GOOD_ISBN}, TODAY), [])


class UnpublishableTests(unittest.TestCase):
    def _pick(self, title, pubdate):
        book = BookInfo(GOOD_ISBN, title, "著者", "出版社", pubdate, "", "")
        c = Candidate("", GOOD_ISBN, "読書メーターで話題", "https://e.com/1", "2026-12-13")
        return choose([verify(c, {GOOD_ISBN: book}, TODAY)], set(), TODAY)

    def test_provisional_title_is_excluded(self):
        self.assertEqual(self._pick("「弱さ」を競いたがる人たち（仮）", "202601"), [])

    def test_future_pubdate_is_excluded(self):
        self.assertEqual(self._pick("未来の本", "20261220"), [])
        self.assertEqual(self._pick("未来の本", "202701"), [])

    def test_published_book_is_kept(self):
        self.assertEqual(len(self._pick("吾輩は猫である", "200306")), 1)
        self.assertEqual(len(self._pick("今月の本", "202612")), 1)
        self.assertEqual(len(self._pick("日付なしの本", "")), 1)


class RunTests(unittest.TestCase):
    def test_end_to_end_with_fixtures(self):
        with tempfile.TemporaryDirectory() as d:
            s = run({"朝番組": RSS}, Path(d), TODAY, fetch=fake_fetch)
            self.assertEqual(s["picked"], 1)
            picks = json.loads((Path(d) / "2026-12-14" / "picks.json").read_text())
            self.assertEqual(picks[0]["isbn"], GOOD_ISBN)
            self.assertTrue(picks[0]["evidence"])
            self.assertEqual(len((Path(d) / "log.jsonl").read_text().splitlines()), 1)

    def test_empty_feeds_is_not_a_crash(self):
        with tempfile.TemporaryDirectory() as d:
            s = run({}, Path(d), TODAY, fetch=fake_fetch)
            self.assertEqual((s["candidates"], s["picked"], s["feeds"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()


class BookmeterTests(unittest.TestCase):
    def test_isbn10_to_13(self):
        from pipeline.bookmeter import isbn10_to_13
        self.assertEqual(isbn10_to_13("4101010013"), "9784101010014")
        self.assertIsNone(isbn10_to_13("4101010014"))      # チェック桁が違う
        self.assertIsNone(isbn10_to_13("B0CXYZ1234"))      # ASIN（本ではない）

    def test_parse_ranking_dedup_and_series_suffix(self):
        from pipeline.bookmeter import parse_ranking
        page = ('<a href="/books/1"><span>カフネ</span></a><a href="/books/1">カフネ</a>'
                '<a href="/books/2">語学の天才まで1億光年 (集英社文庫)</a><a href="/books/3"></a>')
        self.assertEqual(parse_ranking(page),
                         [("/books/1", "カフネ"), ("/books/2", "語学の天才まで1億光年")])

    def test_parse_book_page(self):
        from pipeline.bookmeter import parse_book_page
        self.assertEqual(parse_book_page('<a href="https://www.amazon.co.jp/dp/4101010013?tag=x">'),
                         "9784101010014")
        self.assertIsNone(parse_book_page('<a href="https://www.amazon.co.jp/dp/B0CXYZ1234">'))
        self.assertIsNone(parse_book_page("リンクなし"))

    def test_collect_bookmeter_skips_failures_and_waits(self):
        from pipeline.bookmeter import collect_bookmeter
        pages = {"https://bookmeter.com/": '<a href="/books/1">吾輩は猫である</a><a href="/books/2">壊れた本</a>',
                 "https://bookmeter.com/books/1": '<a href="https://www.amazon.co.jp/dp/4101010013">'}
        def fetch(url):
            if url not in pages:
                raise OSError("fail")
            return pages[url]
        waits = []
        got = collect_bookmeter(fetch, TODAY, sleep=waits.append)
        self.assertEqual([(c.isbn, c.title, c.mentioned_on) for c in got],
                         [(GOOD_ISBN, "吾輩は猫である", "2026-12-14")])
        self.assertEqual(len(waits), 2)

    def test_bookmeter_candidate_goes_through_pipeline(self):
        from pipeline.bookmeter import SOURCE
        cand = Candidate("吾輩は猫である", GOOD_ISBN, SOURCE, "https://bookmeter.com/books/1", "2026-12-14")
        with tempfile.TemporaryDirectory() as d:
            s = run({}, Path(d), TODAY, fetch=fake_fetch, extra=[cand])
        self.assertEqual((s["verified_ok"], s["picked"], s["feeds"]), (1, 1, 1))


class TrendingOnlyTests(unittest.TestCase):
    def test_popular_section_is_ignored(self):
        from pipeline.bookmeter import collect_bookmeter
        top = ('人気の本<a href="/books/9">古い人気本</a>'
               '話題の本<a href="/books/1">吾輩は猫である</a>')
        pages = {"https://bookmeter.com/": top,
                 "https://bookmeter.com/books/1": '<a href="https://www.amazon.co.jp/dp/4101010013">'}
        got = collect_bookmeter(lambda u: pages[u], TODAY, sleep=lambda s: None)
        self.assertEqual([c.title for c in got], ["吾輩は猫である"])


NDL = """<?xml version="1.0"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><channel>
<item><title>吾輩は猫である</title><dc:identifier xsi:type="dcndl:ISBN">978-4-10-101001-4</dc:identifier></item>
<item><title>別の本</title><dc:identifier xsi:type="dcndl:ISBN">4-10-101001-3</dc:identifier></item>
<item><title>吾輩は猫である 愛蔵版</title></item>
</channel></rss>"""


class ResolveTests(unittest.TestCase):
    def test_parse_opensearch(self):
        from pipeline.resolve import parse_opensearch
        self.assertEqual(parse_opensearch(NDL),
                         [("吾輩は猫である", GOOD_ISBN), ("別の本", GOOD_ISBN)])

    def test_resolver_unique_match_only(self):
        from pipeline.resolve import ndl_resolver
        r = ndl_resolver(lambda u: NDL, sleep=lambda s: None)
        self.assertEqual(r("吾輩は猫である"), GOOD_ISBN)
        self.assertIsNone(r("存在しない題名の本"))

    def test_resolver_ambiguous_or_error_gives_none(self):
        from pipeline.resolve import ndl_resolver
        two = NDL.replace("別の本", "吾輩は猫である").replace("4-10-101001-3", "978-4-00-000000-0")
        self.assertIsNone(ndl_resolver(lambda u: two, sleep=lambda s: None)("吾輩は猫である"))
        def boom(u): raise OSError("x")
        self.assertIsNone(ndl_resolver(boom, sleep=lambda s: None)("吾輩は猫である"))

    def test_keyword_filter_and_resolve_in_run(self):
        feeds = {"出版社": """<rss version="2.0"><channel>
<item><title>テレビで紹介『吾輩は猫である』重版決定</title><link>https://e.com/1</link><pubDate>Sun, 13 Dec 2026 08:00:00 +0900</pubDate></item>
<item><title>新刊『関係ない本』発売</title><link>https://e.com/2</link><pubDate>Sun, 13 Dec 2026 08:00:00 +0900</pubDate></item>
</channel></rss>"""}
        from pipeline.resolve import ndl_resolver
        with tempfile.TemporaryDirectory() as d:
            s = run(feeds, Path(d), TODAY, fetch=fake_fetch,
                    resolver=ndl_resolver(lambda u: NDL, sleep=lambda s: None))
        self.assertEqual((s["candidates"], s["verified_ok"], s["picked"]), (1, 1, 1))


RDF = """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns="http://purl.org/rss/1.0/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel rdf:about="https://prtimes.jp/"><title>PR TIMES</title></channel>
<item rdf:about="https://prtimes.jp/main/html/rd/p/1.html"><title>テレビで紹介『吾輩は猫である』書籍が重版決定</title>
<link>https://prtimes.jp/main/html/rd/p/1.html</link><description>文庫版</description><dc:date>2026-12-13T08:00:00+09:00</dc:date></item>
<item rdf:about="https://prtimes.jp/main/html/rd/p/2.html"><title>テレビで紹介『人気の調味料』が話題</title>
<link>https://prtimes.jp/main/html/rd/p/2.html</link><description>食品</description><dc:date>2026-12-13T08:00:00+09:00</dc:date></item>
</rdf:RDF>"""


class PrTimesFeedTests(unittest.TestCase):
    def test_rdf_feed_book_hint_filter_and_date(self):
        from pipeline.collect import BOOK_HINTS, MEDIA_KEYWORDS
        got = collect({"PR TIMES": RDF}, TODAY, MEDIA_KEYWORDS, BOOK_HINTS)
        self.assertEqual([(c.title, c.mentioned_on) for c in got],
                         [("吾輩は猫である", "2026-12-13")])


class StampTests(unittest.TestCase):
    def test_two_runs_same_day_keep_separate_files(self):
        with tempfile.TemporaryDirectory() as d:
            run({}, Path(d), TODAY, fetch=fake_fetch, stamp="0900")
            run({}, Path(d), TODAY, fetch=fake_fetch, stamp="1000")
            names = sorted(p.name for p in (Path(d) / "2026-12-14").iterdir())
        self.assertIn("candidates-0900.json", names)
        self.assertIn("picks-1000.json", names)


class RenderTests(unittest.TestCase):
    PICK = {"rank": 1, "isbn": GOOD_ISBN, "title": "吾輩は<猫>である", "author": "夏目 漱石",
            "publisher": "新潮社", "cover": "javascript:alert(1)", "description": "",
            "evidence": ["PR TIMESで言及（2026-12-13）: https://prtimes.jp/x?a=1&b=2",
                         "書誌データで確認: 吾輩は猫である / 新潮社"]}

    def test_escapes_and_blocks_unsafe_cover(self):
        from pipeline.render import render_site
        out = render_site([self.PICK], TODAY)
        self.assertIn("吾輩は&lt;猫&gt;である", out)
        self.assertNotIn("javascript:", out)
        self.assertIn('href="https://prtimes.jp/x?a=1&amp;b=2"', out)
        self.assertIn("アフィリエイト広告", out)

    def test_reader_friendly_wording_and_names(self):
        from pipeline.render import render_site
        pick = dict(self.PICK, title="ファイア・ドーム = THE FiRE DOME. 上", author="米澤／穂信", publisher="ＫＡＤＯＫＡＷＡ",
                    evidence=["読書メーターで話題で言及（2026-12-13）: https://bookmeter.com/a",
                              "書誌データで確認: x / y"])
        out = render_site([pick], TODAY)
        self.assertIn("ファイア・ドーム 上", out)
        self.assertIn("米澤穂信 / KADOKAWA", out)
        self.assertIn("読書メーターの「話題の本」（12月13日時点）", out)
        self.assertNotIn("書誌データで確認", out)
        self.assertNotIn("言及（", out)

    def test_rakuten_link_with_and_without_affiliate_id(self):
        from pipeline.render import rakuten_link
        self.assertTrue(rakuten_link(GOOD_ISBN).startswith("https://books.rakuten.co.jp/search?sitem="))
        self.assertIn("hb.afl.rakuten.co.jp/hgc/abc123/?pc=", rakuten_link(GOOD_ISBN, "abc123"))

    def test_missing_cover_tries_amazon_google_ndl_then_placeholder(self):
        from pipeline.render import render_site
        pick = dict(self.PICK, cover="")
        out = render_site([pick], TODAY)
        self.assertIn("m.media-amazon.com/images/P/", out)
        self.assertIn("books.google.com/books/content?vid=ISBN", out)
        self.assertIn("ndlsearch.ndl.go.jp/thumbnail/", out)
        self.assertIn("onerror=", out)
        self.assertIn("function cf(i)", out)

    def test_empty_picks_still_renders(self):
        from pipeline.render import render_site
        self.assertIn("本日の掲載はありません", render_site([], TODAY))


class FeedFailureAlertTests(unittest.TestCase):
    def test_failure_is_reported_once_per_day(self):
        import tempfile
        from pathlib import Path
        from pipeline.run_daily import new_failures
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "alert.json"
            self.assertEqual(new_failures(["A", "B"], f, TODAY), ["A", "B"])
            self.assertEqual(new_failures(["A", "C"], f, TODAY), ["C"])


class DailyReportTests(unittest.TestCase):
    def test_text_lists_titles(self):
        from pipeline.run_daily import daily_report_text
        out = daily_report_text([{"title": "本A", "author": "著者A"}, {"title": "本B"}], TODAY)
        self.assertIn("1. 本A（著者A）", out)
        self.assertIn("2. 本B", out)

    def test_sent_once_per_day_after_morning(self):
        import tempfile
        from pathlib import Path
        from pipeline.run_daily import should_send_report
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "r.txt"
            self.assertFalse(should_send_report(f, TODAY, 7))
            self.assertTrue(should_send_report(f, TODAY, 8))
            self.assertFalse(should_send_report(f, TODAY, 9))


class SocialTests(unittest.TestCase):
    def test_post_text_short_and_has_url(self):
        from pipeline import social
        from datetime import date
        picks = [{"title": "あ" * 200, "author": "著者"}, {"title": "b"}]
        t = social.post_text(picks, date(2026, 12, 17))
        self.assertLessEqual(len(t), 120)
        self.assertIn("https://bookselect.jp", t)
        self.assertEqual(social.post_text([], date(2026, 12, 17)), "")

    def test_publish_unset_and_ok(self):
        from pipeline import social
        self.assertEqual(social.publish("x", {}), {"Threads": "未設定"})
        xenv = {"X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_SECRET": "u"}
        self.assertEqual(social.publish("x", xenv, http=lambda r: self.fail("Xへ投稿してはいけない")), {"Threads": "未設定"})
        calls = []
        env = {"THREADS_USER_ID": "1", "THREADS_ACCESS_TOKEN": "t"}
        r = social.publish("x", env, http=lambda req: calls.append(req.full_url) or {"id": "9"})
        self.assertEqual(r["Threads"], "ok")
        self.assertEqual(len(calls), 2)

    def test_x_header_and_once_a_day(self):
        from pipeline import social
        from datetime import date
        from pathlib import Path
        import tempfile
        env = {"X_API_KEY": "k", "X_API_SECRET": "s", "X_ACCESS_TOKEN": "t", "X_ACCESS_SECRET": "u"}
        h = social.x_auth_header("POST", "https://api.x.com/2/tweets", env, "n", "1")
        self.assertIn("oauth_signature=", h)
        f = Path(tempfile.mkdtemp()) / "s.txt"
        d = date(2026, 12, 17)
        self.assertFalse(social.should_post(f, d, 8))
        self.assertTrue(social.should_post(f, d, 9))
        self.assertFalse(social.should_post(f, d, 10))


class AccessReportTest(unittest.TestCase):
    def test_summary_counts_humans_only(self):
        from datetime import date
        from pipeline import access_report as ar
        L = lambda ip, path, ref, ua, st="200", t="16/Dec/2026:10:00:00 +0900": (
            f'{ip} - - [{t}] "GET {path} HTTP/1.1" {st} 100 "{ref}" "{ua}"')
        lines = [
            L("1.1.1.1", "/", "https://t.co/x", "Mozilla/5.0"),
            L("1.1.1.1", "/", "-", "Mozilla/5.0"),
            L("2.2.2.2", "/", "https://www.threads.com/", "Mozilla/5.0"),
            L("3.3.3.3", "/", "-", "Googlebot/2.1"),
            L("4.4.4.4", "/hero.jpg", "-", "Mozilla/5.0"),
            L("5.5.5.5", "/", "-", "Mozilla/5.0", t="15/Dec/2026:10:00:00 +0900"),
            L("1.1.1.1", "/go/9784101215112/", "https://bookselect.jp/", "Mozilla/5.0"),
        ]
        s = ar.summarize(lines, date(2026, 12, 16))
        self.assertEqual((s["views"], s["visitors"]), (3, 2))
        self.assertEqual(s["sources"]["X"], 1)
        self.assertEqual(s["sources"]["Threads"], 1)
        self.assertEqual(s["clicks"]["9784101215112"], 1)
        self.assertIn("訪問者 約2人", ar.report_text(s, date(2026, 12, 16)))


class DashboardTest(unittest.TestCase):
    def test_build_writes_page_outside_public_site(self):
        import tempfile
        from datetime import date
        from pathlib import Path
        from pipeline import dashboard
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "logs").mkdir()
            (t / "logs" / "access.log").write_text(
                '1.1.1.1 - - [16/Dec/2026:10:00:00 +0900] "GET / HTTP/1.1" 200 1 "https://t.co/a" "Mozilla/5.0"\n'
                '1.1.1.1 - - [16/Dec/2026:10:01:00 +0900] "GET /go/9784101215112/ HTTP/1.1" 200 1 "https://bookselect.jp/" "Mozilla/5.0"\n')
            out = t / "private" / "d"
            self.assertTrue(dashboard.build(t / "logs", t / "data", out, date(2026, 12, 17), "12/17 10:00"))
            self.assertFalse(dashboard.build(t / "logs", t / "data", out, date(2026, 12, 17), "x"))
            self.assertFalse((t / "site").exists())
            page = (out / "index.html").read_text()
            self.assertIn("訪問者", page)
            self.assertIn("noindex", page)
            self.assertIn("まだ接続していません", page)


class SnsStatsTest(unittest.TestCase):
    def test_threads_views_saved(self):
        import json, tempfile
        from datetime import date
        from pathlib import Path
        from pipeline import sns_stats
        calls = []
        def fake(url):
            calls.append(url)
            return {"data": [{"name": "views", "total_value": {"value": 42}}]}
        with tempfile.TemporaryDirectory() as t:
            err = sns_stats.update(Path(t), {"THREADS_USER_ID": "1", "THREADS_ACCESS_TOKEN": "x"}, date(2026, 12, 17), fake)
            self.assertEqual(err, "")
            saved = json.loads((Path(t) / "sns_stats.json").read_text())
            self.assertEqual(saved["Threads"]["2026-12-16"], 42)
            self.assertEqual(len(calls), 2)
            self.assertIn("未設定", sns_stats.update(Path(t), {}, date(2026, 12, 17), fake))
        self.assertEqual(sns_stats.parse_views({"data": [{"name": "views", "values": [{"value": 3}, {"value": 4}]}]}), 7)


class CoversTest(unittest.TestCase):
    def test_blank_google_falls_back_to_ndl(self):
        from pipeline import covers
        sizes = {"books.google.com": 1500, "ndlsearch": 9000}
        get = lambda url: b"x" * next(v for k, v in sizes.items() if k in url)
        self.assertIn("ndlsearch", covers.resolve_cover("9784000235037", get))

    def test_good_google_kept_and_none_is_empty(self):
        from pipeline import covers
        self.assertIn("books.google.com", covers.resolve_cover("9784000235037", lambda u: b"x" * (8000 if "google" in u else 100)))
        self.assertEqual(covers.resolve_cover("9784000235037", lambda u: b"x" * 100), "")
        def boom(u):
            raise OSError("x")
        self.assertEqual(covers.resolve_cover("9784000235037", boom), "")


class ArchiveTests(unittest.TestCase):
    def test_history_book_page_archive_sitemap(self):
        from pipeline import archive
        from pipeline.render import archive_page, book_page, sitemap_xml
        d = Path(tempfile.mkdtemp())
        pick = {"isbn": "9784101010014", "title": "吾輩は猫である", "author": "夏目漱石", "publisher": "新潮社",
                "cover": "", "description": "あらすじ", "evidence": ["読書メーターで言及（2026-12-13）: https://example.com/a"]}
        for day, stamp in (("2026-12-13", "0800"), ("2026-12-14", "0900"), ("2026-12-14", "1000")):
            (d / day).mkdir(exist_ok=True)
            (d / day / f"picks-{stamp}.json").write_text(json.dumps([pick], ensure_ascii=False))
        h = archive.load_history(d)
        b = h["9784101010014"]
        self.assertEqual((b["first"], b["last"]), ("2026-12-13", "2026-12-14"))
        self.assertEqual(len(b["evidence"]), 1)
        page = book_page(b)
        self.assertIn("https://bookselect.jp/book/9784101010014/", page)
        self.assertIn("https://example.com/a", page)
        self.assertIn("beingmercury", page)
        a = archive_page(archive.by_day(h))
        self.assertLess(a.index("2026-12-14"), a.index("2026-12-13"))
        self.assertIn("/book/9784101010014/", a)
        sm = sitemap_xml(date(2026, 12, 18), h)
        self.assertIn("https://bookselect.jp/archive/", sm)
        self.assertIn("/book/9784101010014/", sm)

    def test_empty_data_dir(self):
        from pipeline import archive
        self.assertEqual(archive.load_history(Path(tempfile.mkdtemp()) / "none"), {})


class WeeklyTests(unittest.TestCase):
    def test_should_run_only_sunday_evening_once(self):
        from pipeline import weekly
        f = Path(tempfile.mkdtemp()) / "w.txt"
        self.assertFalse(weekly.should_run(f, date(2026, 12, 18), 21))   # 金曜
        self.assertFalse(weekly.should_run(f, date(2026, 12, 20), 19))   # 日曜の昼
        self.assertTrue(weekly.should_run(f, date(2026, 12, 20), 21))
        self.assertFalse(weekly.should_run(f, date(2026, 12, 20), 22))

    def test_build_low_traffic_does_not_judge(self):
        from pipeline import weekly
        d = Path(tempfile.mkdtemp())
        (d / "log.jsonl").write_text(json.dumps({"date": "2026-12-19", "candidates": 12, "picked": 8}) + "\n")
        ln = '1.2.3.4 - - [19/Dec/2026:10:00:00 +0900] "GET /book/9784101010014/ HTTP/1.1" 200 5 "https://x.com/a" "Mozilla/5.0"'
        go = '1.2.3.4 - - [19/Dec/2026:10:01:00 +0900] "GET /go/9784101010014/ HTTP/1.1" 200 5 "https://bookselect.jp/book/9784101010014/" "Mozilla/5.0"'
        text = weekly.build([ln, go], d, date(2026, 12, 20), {"9784101010014": "吾輩は猫である"})
        self.assertIn("楽天ブックスへのクリック 1回", text)
        self.assertIn("X 1", text)
        self.assertIn("判定しません", text)
        self.assertIn("吾輩は猫である", text)


class GoalsTests(unittest.TestCase):
    GOAL = {"monthly_visitors": {"2027-01": 500, "2027-02": 1000, "2027-09": 10000}, "search_growth": 0.30, "sns_share": 0.10}

    def _days(self, d, start, n, src, pages=None):
        (d / "stats").mkdir(exist_ok=True)
        for i in range(n):
            day = start + timedelta(days=i)
            (d / "stats" / f"{day.isoformat()}.json").write_text(json.dumps(
                {"visitors": sum(src.values()), "visitor_sources": src, "clicks": {}, "pages": pages or {}}))

    def test_source_groups(self):
        from pipeline import access_report as ar, goals
        cases = {"https://www.google.com/": "検索", "https://www.google.co.jp/": "検索",
                 "android-app://com.google.android.googlequicksearchbox/": "検索",
                 "https://search.yahoo.co.jp/": "検索", "https://www.bing.com/": "検索",
                 "https://t.co/a": "SNS", "https://l.threads.com/": "SNS", "https://l.instagram.com/": "SNS",
                 "https://mail.google.com/": "ほかのサイト", "https://example.com/": "ほかのサイト",
                 "-": goals.DIRECT, "https://bookselect.jp/x": goals.DIRECT}
        for ref, want in cases.items():
            self.assertEqual(goals.group_of(ar.source_of(ref)), want, ref)

    def test_each_visitor_counted_once_by_outside_source(self):
        from pipeline import access_report as ar
        ln = lambda ip, path, ref: (f'{ip} - - [19/Dec/2026:10:00:00 +0900] "GET {path} HTTP/1.1" 200 5 "{ref}" "Mozilla/5.0"')
        s = ar.summarize([ln("1.1.1.1", "/", "https://t.co/x"), ln("1.1.1.1", "/archive/", "https://bookselect.jp/"),
                          ln("2.2.2.2", "/", "-"), ln("2.2.2.2", "/hero.jpg", "-")], date(2026, 12, 19))
        self.assertEqual(dict(s["visitor_sources"]), {"X": 1, "直接・その他": 1})
        self.assertEqual(sum(s["visitor_sources"].values()), s["visitors"])

    def test_progress_mid_month(self):
        from pipeline import goals
        d = Path(tempfile.mkdtemp())
        self._days(d, date(2027, 1, 1), 31, {"Google検索": 10, "X": 2, "直接・その他": 8})
        self._days(d, date(2027, 2, 1), 14, {"Google検索": 14, "X": 1, "直接・その他": 15})
        p = goals.progress(d, self.GOAL, date(2027, 2, 15))
        self.assertEqual((p["month"], p["final"], p["visitors"], p["pace"]), (date(2027, 2, 1), False, 420, 900))
        self.assertAlmostEqual(p["search_growth"], 0.4)
        text = "\n".join(goals.lines(p))
        self.assertIn("+40%（目標 +30%、達成）", text)
        self.assertIn("3%（目標 10%以上、未達）", text)
        self.assertIn("2027年2月の目標 1,000人の90%（最終目標は2027年9月に月10,000人）", text)

    def test_first_week_reports_finished_month(self):
        from pipeline import goals
        d = Path(tempfile.mkdtemp())
        self._days(d, date(2026, 12, 17), 18, {"直接・その他": 5})
        p = goals.progress(d, self.GOAL, date(2027, 1, 3))
        self.assertEqual((p["month"], p["final"], p["days"]), (date(2026, 12, 1), True, 15))
        self.assertIsNone(p["search_growth"])
        self.assertIn("12月の結果", goals.lines(p)[0])
        # 月の最初の7日目までは前の月、8日目からは今の月
        self.assertEqual(goals.progress(d, self.GOAL, date(2027, 1, 8))["month"], date(2027, 1, 1))

    def test_monthly_targets(self):
        from pipeline import goals
        self.assertEqual(goals.target_for(self.GOAL, date(2026, 12, 27)), ("2027-01", 500))
        self.assertEqual(goals.target_for(self.GOAL, date(2027, 2, 1)), ("2027-02", 1000))
        self.assertEqual(goals.target_for(self.GOAL, date(2028, 1, 1)), ("2027-09", 10000))
        d = Path(tempfile.mkdtemp())
        self._days(d, date(2027, 1, 1), 34, {"X": 20})
        text = "\n".join(goals.lines(goals.progress(d, self.GOAL, date(2027, 2, 4))))
        self.assertIn("620人。目標 500人の124%（達成）", text)
        self.assertIn("月600人。2027年2月の目標 1,000人の60%", text)

    def test_repo_goals_file_is_valid(self):
        from pipeline import goals
        g = goals.load(Path(__file__).resolve().parent.parent / "config" / "goals.json")
        self.assertEqual(goals.target_for(g, date(2027, 3, 1)), ("2027-03", 2000))
        goals.lines(goals.progress(Path(tempfile.mkdtemp()), g, date(2026, 12, 27)))

    def test_change_lines_explain_difference(self):
        from pipeline import goals
        d = Path(tempfile.mkdtemp())
        self._days(d, date(2027, 1, 3), 7, {"Google検索": 2, "X": 3}, {"/": 5})
        self._days(d, date(2027, 1, 10), 7, {"Google検索": 6, "X": 1}, {"/": 5, "/special/award/": 4})
        text = "\n".join(goals.change_lines(d, date(2027, 1, 17), {}, {"award": "芥川賞"}))
        self.assertIn("35人 → 49人（+14人、+40%）", text)
        self.assertIn("Google検索 +28人、X -14人", text)
        self.assertIn("特集「芥川賞」 +28回", text)
        self.assertNotIn("トップページ", text)

    def test_no_comparison_when_previous_week_incomplete(self):
        from pipeline import goals
        d = Path(tempfile.mkdtemp())
        self._days(d, date(2026, 12, 17), 10, {"X": 20})
        text = "\n".join(goals.change_lines(d, date(2026, 12, 27), {}, {}))
        self.assertIn("まだ比べられません", text)
        self.assertNotIn("→", text)

    def test_empty_data_does_not_crash(self):
        from pipeline import goals
        d = Path(tempfile.mkdtemp())
        self.assertEqual(len(goals.lines(goals.progress(d, self.GOAL, date(2027, 1, 17)))), 4)
        goals.change_lines(d, date(2027, 1, 17), {}, {})

    def test_snapshot_keeps_fuller_count_when_log_rotates_away(self):
        from pipeline import dashboard
        d = Path(tempfile.mkdtemp())
        ln = lambda ip: f'{ip} - - [05/Dec/2026:10:00:00 +0900] "GET / HTTP/1.1" 200 5 "https://t.co/a" "Mozilla/5.0"'
        day = date(2026, 12, 5)
        dashboard.snapshot(d, d, day, [ln("1.1.1.1"), ln("2.2.2.2")], only_if_seen=True)
        dashboard.snapshot(d, d, day, [ln("1.1.1.1")], only_if_seen=True)
        self.assertEqual(json.loads((d / "stats" / "2026-12-05.json").read_text())["visitors"], 2)

    def test_weekly_run_and_dashboard_show_goals(self):
        from pipeline import dashboard, weekly
        d = Path(tempfile.mkdtemp())
        logs = d / "logs"
        logs.mkdir()
        (logs / "access.log").write_text('1.1.1.1 - - [19/Dec/2026:10:00:00 +0900] "GET / HTTP/1.1" 200 5 "https://t.co/a" "Mozilla/5.0"\n'
                                         '9.9.9.9 - - [20/Dec/2026:10:00:00 +0900] "GET / HTTP/1.1" 200 5 "https://t.co/a" "Mozilla/5.0"\n')
        g = d / "goals.json"
        g.write_text(json.dumps(self.GOAL))
        text = weekly.run(logs, d, date(2026, 12, 20), {}, g)
        self.assertIn("12/13〜12/19", text)
        self.assertIn("訪問者（日ごとの合計）1人", text)   # 途中の今日は入れない
        self.assertIn("目標の進み具合", text)
        self.assertIn("SNS 1", text)
        dashboard.build(logs, d, d / "out", date(2026, 12, 20), "x", g)
        self.assertIn("目標の進み具合", (d / "out" / "index.html").read_text())
        dashboard.build(logs, d, d / "out", date(2026, 12, 20), "x", d / "none.json")
        self.assertNotIn("目標の進み具合", (d / "out" / "index.html").read_text())


class HumanCountTests(unittest.TestCase):
    def _ln(self, ip, path, ref="-", ua="Mozilla/5.0", status=200):
        return f'{ip} - - [19/Dec/2026:10:00:00 +0900] "GET {path} HTTP/1.1" {status} 5 "{ref}" "{ua}"'

    def test_only_humans_counted(self):
        from pipeline import access_report as ar
        lines = [
            self._ln("1.1.1.1", "/"), self._ln("1.1.1.1", "/hero.jpg"),                 # 写真まで読んだ＝人
            self._ln("2.2.2.2", "/"),                                                      # ページだけ＝巡回
            self._ln("3.3.3.3", "/book/9784101010014/", ref="https://t.co/x"),            # 参照元あり＝人
            self._ln("4.4.4.4", "/", ua="Googlebot/2.1"),                                  # 名乗るボット
            self._ln("5.5.5.5", "/", ), self._ln("5.5.5.5", "/go/9784101010014/", ref="https://bookselect.jp/"),   # 写真を読まずリンクだけ開く＝巡回
            self._ln("6.6.6.6", "/"), self._ln("6.6.6.6", "/go/9784101010014/"),         # 参照元なしで中継ページを読む＝巡回
        ]
        s = ar.summarize(lines, date(2026, 12, 19))
        self.assertEqual(s["visitors"], 2)
        self.assertEqual(s["views"], 2)
        self.assertEqual(s["raw_views"], 5)
        self.assertEqual(sum(s["clicks"].values()), 0)

    SITE = "https://bookselect.jp/"

    def _go(self, ip, n, hms="10:00:00"):
        return self._ln(ip, f"/go/{9784000000000 + n}/", ref=self.SITE).replace("10:00:00", hms)

    def _clicks(self, lines):
        from pipeline import access_report as ar
        s = ar.summarize(lines, date(2026, 12, 19))
        return sum(s["clicks"].values()), s["visitors"]

    def test_crawler_claiming_site_referer_is_not_counted(self):
        one_ip = [self._ln("1.1.1.1", "/")] + [self._go("1.1.1.1", i) for i in range(40)]
        self.assertEqual(self._clicks(one_ip), (0, 0))
        many_ips = [self._ln("1.1.1.1", "/")] + [self._go(f"2.2.2.{i}", i) for i in range(40)]
        self.assertEqual(self._clicks(many_ips), (0, 0))

    def test_burst_is_not_counted_even_with_photo(self):
        page = [self._ln("1.1.1.1", "/"), self._ln("1.1.1.1", "/hero.jpg")]
        self.assertEqual(self._clicks(page + [self._go("1.1.1.1", i, f"10:0{i}:00") for i in range(5)]), (5, 1))
        self.assertEqual(self._clicks(page + [self._go("1.1.1.1", i, f"10:0{i}:00") for i in range(6)]), (0, 1))
        slow = [self._go("1.1.1.1", i, f"1{i}:00:00") for i in range(6)]      # 時間をあけて見た人は残す
        self.assertEqual(self._clicks(page + slow[::-1]), (6, 1))              # 記録の並び順によらない

    def test_same_person_same_book_counted_once(self):
        page = [self._ln("1.1.1.1", "/", ref="https://t.co/x"), self._ln("2.2.2.2", "/hero.jpg"), self._ln("2.2.2.2", "/")]
        taps = [self._go("1.1.1.1", 1), self._go("1.1.1.1", 1, "12:00:00"), self._go("2.2.2.2", 1)]
        self.assertEqual(self._clicks(page + taps), (2, 2))

    def test_dashboard_compares_site_and_rakuten_clicks(self):
        from pipeline import dashboard
        hist = [(date(2026, 12, 24), {"visitors": 7, "clicks": {"9784101010014": 3}}),
                (date(2026, 12, 25), {"visitors": 1, "clicks": {}})]
        sales = [{"date": "2026-12-24", "clicks": 2, "orders": 0, "amount": 0, "reward": 0}]
        page = dashboard.render(hist, {}, None, sales, "x")
        self.assertIn("<td>12/24</td><td>3</td><td>2</td>", page)
        self.assertIn("<td>12/25</td><td>0</td><td>未取得</td>", page)
        self.assertIn("未取得", dashboard.render(hist, {}, None, None, "x"))


class CoverTests(unittest.TestCase):
    def test_isbn10_and_order(self):
        from pipeline import covers
        self.assertEqual(covers.isbn13_to_10("9784000235037"), "4000235036")
        self.assertEqual(covers.isbn13_to_10("9784101010014"), "4101010013")
        self.assertIsNone(covers.isbn13_to_10("9791234567890"))
        seen = []

        def get(url):
            seen.append(url)
            return b"x" * 5000 if "amazon" in url else b"x" * 100
        self.assertIn("m.media-amazon.com/images/P/4000235036", covers.resolve_cover("9784000235037", get))
        self.assertEqual(len(seen), 1)

    def test_falls_through_blank_images(self):
        from pipeline import covers
        got = covers.resolve_cover("9784000235037", lambda u: b"x" * 100 if "amazon" in u else b"x" * 9000)
        self.assertIn("books.google.com", got)
        self.assertEqual(covers.resolve_cover("9784000235037", lambda u: b""), "")

    def test_render_without_cover_tries_amazon_first(self):
        from pipeline.render import _cover
        h = _cover({"title": "題", "isbn": "9784000235037", "cover": ""})
        self.assertIn("m.media-amazon.com", h)
        self.assertIn("books.google.com", h)   # data-fb


class FairChooseTests(unittest.TestCase):
    @staticmethod
    def _v(i, pub, rank, isbn=None):
        isbn = isbn or f"97840{i:07d}"
        book = BookInfo(isbn, f"本{i}", "著者", pub, "202612", "", "")
        c = Candidate("", isbn, "読書メーターで話題", f"https://e.com/{i}", TODAY.isoformat(), rank)
        return Verified(c, book, True, "", ["根拠"])

    def test_publisher_key_groups_kadokawa(self):
        from pipeline.choose import publisher_key
        for n in ("KADOKAWA", "角川書店", "角川文庫", "Kadokawa", "富士見書房"):
            self.assertEqual(publisher_key(n), "kadokawa")
        self.assertNotEqual(publisher_key("角川春樹事務所"), "kadokawa")
        self.assertEqual(publisher_key(""), "")

    def test_cap_per_publisher_and_backfill(self):
        # 上位8位が全部KADOKAWAでも、2冊までにして他社を入れる。他社が足りなければ埋める。
        vs = [self._v(i, "KADOKAWA", i) for i in range(1, 9)] + [self._v(i, f"出版社{i}", i) for i in range(9, 17)]
        picks = choose(vs, set(), TODAY)
        self.assertEqual(len(picks), 8)
        self.assertEqual(sum(1 for p in picks if p["publisher"] == "KADOKAWA"), 2)
        only = choose([self._v(i, "KADOKAWA", i) for i in range(1, 6)], set(), TODAY)
        self.assertEqual(len(only), 5)

    def test_rank_beats_isbn_order(self):
        # 同じ条件なら順位の高い本が上。ISBNの小さい本が有利にならない。
        low_isbn = self._v(1, "A社", 30, "9784000000001")
        high_rank = self._v(2, "B社", 1, "9784999999990")
        picks = choose([low_isbn, high_rank], set(), TODAY)
        self.assertEqual(picks[0]["title"], "本2")

    def test_tiebreak_not_by_isbn_prefix(self):
        # 順位なし・同点のとき、ISBNの小さい順にはならず、日によって並びが変わる。
        from datetime import date as d
        vs = [self._v(i, f"社{i}", 0) for i in range(1, 11)]
        a = [p["isbn"] for p in choose(vs, set(), d(2026, 12, 18))]
        b = [p["isbn"] for p in choose(vs, set(), d(2026, 12, 19))]
        self.assertNotEqual(a, sorted(a))
        self.assertNotEqual(a, b)


class ReviewSlotTests(unittest.TestCase):
    """書評などの枠: 読書メーターだけで8冊が埋まらないようにする。"""
    _bm = staticmethod(FairChooseTests._v)

    @staticmethod
    def _rv(i, pub, url=None, day=TODAY.isoformat()):
        isbn = f"97841{i:07d}"
        book = BookInfo(isbn, f"書評本{i}", "著者", pub, "202612", "", "")
        c = Candidate("", isbn, "読売新聞の書評", url or f"https://r.com/{i}", day)
        return Verified(c, book, True, "", ["根拠"])

    @staticmethod
    def _reviewed(picks):
        return [p for p in picks if p["media"] != ["読書メーターで話題"]]

    def test_four_reviewed_books_alternate_with_ranking(self):
        vs = [self._bm(i, f"社{i}", i) for i in range(1, 21)] + [self._rv(i, f"評{i}") for i in range(1, 11)]
        picks = choose(vs, set(), TODAY)
        self.assertEqual(len(picks), 8)
        self.assertEqual([p["title"] for p in picks[::2]], ["本1", "本2", "本3", "本4"])
        self.assertEqual(len(self._reviewed(picks[1::2])), 4)
        self.assertEqual([p["rank"] for p in picks], list(range(1, 9)))
        self.assertFalse([k for p in picks for k in p if k.startswith("_")])   # 内部用の値を残さない

    def test_short_side_is_filled_by_the_other(self):
        bm = [self._bm(i, f"社{i}", i) for i in range(1, 21)]
        rv = [self._rv(i, f"評{i}") for i in range(1, 11)]
        self.assertEqual(len(self._reviewed(choose(bm + rv[:1], set(), TODAY))), 1)
        self.assertEqual(len(choose(bm + rv[:1], set(), TODAY)), 8)
        self.assertEqual(len(choose(rv, set(), TODAY)), 8)          # 読書メーターが取れない日
        self.assertEqual(len(self._reviewed(choose(bm[:2] + rv, set(), TODAY))), 6)

    def test_one_book_per_article(self):
        # 1本の書評が上下巻を取り上げていても、枠を2つ使わない。
        bm = [self._bm(i, f"社{i}", i) for i in range(1, 21)]
        rv = [self._rv(1, "A", "https://r.com/x"), self._rv(2, "B", "https://r.com/x"), self._rv(3, "C", day="2026-12-10")]
        self.assertEqual(len(self._reviewed(choose(bm + rv, set(), TODAY))), 2)

    def test_publisher_cap_covers_both_sides(self):
        vs = [self._bm(i, "新潮社", i) for i in range(1, 5)] + [self._bm(i, f"社{i}", i) for i in range(5, 15)]
        vs += [self._rv(i, "新潮社") for i in range(1, 5)] + [self._rv(i, f"評{i}") for i in range(5, 10)]
        picks = choose(vs, set(), TODAY)
        self.assertEqual(len(picks), 8)
        self.assertEqual(sum(p["publisher"] == "新潮社" for p in picks), 2)
        self.assertEqual(len(self._reviewed(picks)), 4)

    def test_book_in_both_counts_as_reviewed(self):
        both = self._bm(1, "社1", 1)
        review = Verified(Candidate("", both.book.isbn, "読売新聞の書評", "https://r.com/1", TODAY.isoformat()),
                          both.book, True, "", ["根拠"])
        vs = [both, review] + [self._bm(i, f"社{i}", i) for i in range(2, 21)] + [self._rv(i, f"評{i}") for i in range(2, 11)]
        picks = choose(vs, set(), TODAY)
        self.assertEqual(len(self._reviewed(picks)), 4)
        self.assertIn(both.book.isbn, [p["isbn"] for p in picks])


class FunnelReportTests(unittest.TestCase):
    def test_report_shows_publishers_and_funnel(self):
        from pipeline.run_daily import daily_report_text
        summ = {"by_source": {"読書メーターで話題": {"candidates": 40, "ok": 31}, "PR TIMES": {"candidates": 5, "ok": 0}},
                "rejected": {"発売日が古い": 5, "ISBNが見つからない": 9}}
        out = daily_report_text([{"title": "A", "publisher": "KADOKAWA"}, {"title": "B", "publisher": "KADOKAWA"},
                                 {"title": "C", "publisher": "岩波書店"}], TODAY, summ)
        self.assertIn("出版社: KADOKAWA2、岩波書店1", out)
        self.assertIn("PR TIMES 0/5", out)
        self.assertIn("ISBNが見つからない 9件", out)
        self.assertNotIn("集めた候補", daily_report_text([{"title": "A"}], TODAY))


class RakutenBlurbTests(unittest.TestCase):
    BODY = json.dumps({"Items": [{"itemCaption": "火災で閉ざされた街で、少女が真実を探す長編。読み終えたあと、窓の外の景色が少し違って見える物語。", "reviewCount": 12,
                                  "reviewAverage": "4.33", "size": "2", "salesDate": "2026年11月27日"}]})

    def test_parse_and_enrich_uses_cache_once_a_day(self):
        from pipeline import rakuten
        calls = []

        def fetch(url, headers):
            calls.append((url, headers))
            return self.BODY
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "c.json"
            picks = [{"isbn": GOOD_ISBN, "description": ""}]
            env = {"RAKUTEN_APP_ID": "a", "RAKUTEN_ACCESS_KEY": "k"}
            self.assertEqual(rakuten.enrich(picks, env, cache, TODAY, fetch, delay=0), 1)
            rakuten.enrich([{"isbn": GOOD_ISBN}], env, cache, TODAY, fetch, delay=0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], {"accessKey": "k"})
        r = picks[0]["rakuten"]
        self.assertEqual((r["size"], r["review_count"], r["review_average"]), ("文庫", 12, 4.3))
        self.assertTrue(picks[0]["description"].startswith("火災で"))

    def test_no_keys_means_no_calls(self):
        from pipeline import rakuten
        with tempfile.TemporaryDirectory() as d:
            n = rakuten.enrich([{"isbn": GOOD_ISBN}], {}, Path(d) / "c.json", TODAY,
                               lambda u, h: self.fail("called"), delay=0)
        self.assertEqual(n, 0)

    def test_blurb_rules_and_saved_once(self):
        from pipeline import blurb
        self.assertEqual(blurb.clean("「静かな夜に、ゆっくり読みたい一冊です。」"), "静かな夜に、ゆっくり読みたい一冊です。")
        self.assertEqual(blurb.clean("涙が止まらない！"), "")
        self.assertEqual(blurb.clean("あ" * 60), "")
        calls = []

        def gen(title, caption):
            calls.append(title)
            return "静かな夜に、ゆっくり読みたい一冊です。"
        cap = "あらすじ" * 15
        with tempfile.TemporaryDirectory() as d:
            store = Path(d) / "b.json"
            p = {"isbn": GOOD_ISBN, "title": "t", "rakuten": {"caption": cap}}
            env = {"ANTHROPIC_API_KEY": "x"}
            blurb.add_blurb(p, env, store, gen)
            p2 = {"isbn": GOOD_ISBN, "title": "t", "rakuten": {"caption": cap}}
            blurb.add_blurb(p2, env, store, gen)
            self.assertEqual(blurb.add_blurb({"isbn": "9784000000000", "title": "u"}, env, store, gen), "")
        self.assertEqual(calls, ["t"])
        self.assertEqual(p2["blurb"], "静かな夜に、ゆっくり読みたい一冊です。")

    def test_render_shows_meta_blurb_and_synopsis(self):
        from pipeline.render import book_page, render_site
        pick = {"isbn": GOOD_ISBN, "title": "本", "author": "a", "publisher": "p", "cover": "",
                "description": "あらすじ。" * 50, "blurb": "静かな夜に。",
                "rakuten": {"size": "文庫", "sales_date": "2026年11月27日", "review_count": 12, "review_average": 4.3},
                "evidence": []}
        out = render_site([pick, dict(pick, blurb="")], TODAY)
        self.assertIn("文庫 ｜ 2026年11月発売", out)
        self.assertIn("4.3（楽天ブックスのレビュー12件）", out)
        self.assertIn('class="blurb">静かな夜に。', out)
        self.assertIn("あらすじを全部読む", out)
        self.assertNotIn("レビュー2件", render_site([dict(pick, rakuten={"review_count": 2, "review_average": 5.0})], TODAY))
        self.assertIn("出版社による内容紹介", book_page(pick))


class WhoMentionedTests(unittest.TestCase):
    def test_headline_kept_and_shown(self):
        cs = collect({"毎日新聞": RSS}, TODAY)
        c = next(c for c in cs if c.isbn == GOOD_ISBN)
        self.assertEqual(c.headline, "朝番組で紹介 『吾輩は猫である』")
        v = verify(c, openbd.lookup([GOOD_ISBN], fake_fetch), TODAY)
        self.assertIn("毎日新聞「朝番組で紹介 『吾輩は猫である』」で言及（2026-12-13）", v.evidence[0])
        from pipeline.render import render_site
        out = render_site([{"isbn": GOOD_ISBN, "title": "t", "author": "", "publisher": "", "cover": "",
                            "evidence": ["読書メーターで話題で言及（2026-12-13・3位）: https://bookmeter.com/b",
                                         v.evidence[0]]}], TODAY)
        self.assertIn("毎日新聞「朝番組で紹介 『吾輩は猫である』」（12月13日）", out)
        self.assertIn("読書メーターの「話題の本」3位（12月13日時点）", out)
        self.assertIn(">毎日新聞で紹介<", out)


BB_RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>『東京大学　死を考える教室』堀江宗正著（イースト・プレス）</title><link>https://www.bookbang.jp/review/article/841361</link>
<pubDate>Fri, 18 Dec 2026 20:20:00 +0000</pubDate></item>
<item><title>インタビュー</title><link>https://www.bookbang.jp/review/article/9</link><pubDate>Fri, 18 Dec 2026 20:20:00 +0000</pubDate></item>
</channel></rss>"""
BB_PAGE = """<article class="box_article article_detail">
<ul class="categories_list">
<li><a href="https://www.bookbang.jp/publisher/yomiuri-shimbun">読売新聞</a></li>
<li>［<a href="/review">レビュー</a>］</li></ul>
<dt>ISBN</dt>
<dd>9784101010014</dd>
<p class="reviewer">
［レビュアー］
<a href="https://www.bookbang.jp/reviewer/article/772556">奥野克巳</a>（人類学者・立教大教授）</p>"""


class BookBangTests(unittest.TestCase):
    def test_collect_names_outlet_and_reviewer_and_reads_each_page_once(self):
        from pipeline.bookbang import collect_bookbang
        calls = []

        def fetch(url):
            calls.append(url)
            if url.endswith("/rss"):
                return BB_RSS
            return BB_PAGE if url.endswith("841361") else "<p>インタビュー記事</p>"
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d) / "bb.json"
            cs = collect_bookbang(fetch, date(2026, 12, 19), cache, sleep=lambda s: None)
            cs2 = collect_bookbang(fetch, date(2026, 12, 19), cache, sleep=lambda s: None)
        self.assertEqual(len(cs), 1)
        c = cs[0]
        self.assertEqual((c.isbn, c.source, c.mentioned_on), (GOOD_ISBN, "読売新聞の書評", "2026-12-19"))
        self.assertEqual(c.headline, "評者 奥野克巳さん（人類学者・立教大教授）")
        self.assertEqual(len([u for u in calls if "article" in u]), 2)   # 2回目は読み直さない
        self.assertEqual(len(cs2), 1)
        v = verify(c, openbd.lookup([GOOD_ISBN], fake_fetch), date(2026, 12, 19))
        from pipeline.render import render_site
        out = render_site([{"isbn": GOOD_ISBN, "title": "t", "author": "", "publisher": "", "cover": "",
                            "evidence": v.evidence}], date(2026, 12, 19))
        self.assertIn("読売新聞の書評で、奥野克巳さん（人類学者・立教大教授）が紹介（12月19日）", out)
        self.assertIn(">読売新聞の書評で紹介<", out)


BM_BOOK = ('<div class="current-book-detail"><p class="current-book-detail__binding-name">形式：文庫</p></div>'
           '<a href="https://www.amazon.co.jp/dp/4101010013">x</a>'
           '<dl class="bm-details-side"><dt class="bm-details-side__title">登録数</dt><dd class="bm-details-side__item">'
           '<span class="span bm-details-side__pickup">20180</span><span class="bm-details-side__unit">登録</span></dd>'
           '<dt class="bm-details-side__title">ページ数</dt><dd class="bm-details-side__item"><span>306</span>'
           '<span class="bm-details-side__unit">ページ</span></dd><dt>あらすじ</dt><dd><div class="toggle-text">'
           '<div class="book-summary__default"><p>1度限りの大トリック!<br>劇中の殺人は真実か?</p></div></div></dd></dl>')


class BookmeterDetailsTests(unittest.TestCase):
    def test_details_parsed_and_shown(self):
        from pipeline.bookmeter import collect_bookmeter, parse_book_details
        d = parse_book_details(BM_BOOK)
        self.assertEqual(d, {"summary": "1度限りの大トリック! 劇中の殺人は真実か?", "registrations": 20180,
                             "pages": 306, "binding": "文庫"})
        details = {}
        pages = {"https://bookmeter.com/": '話題の本<a href="/books/1">吾輩は猫である</a>', "https://bookmeter.com/books/1": BM_BOOK}
        collect_bookmeter(lambda u: pages[u], TODAY, sleep=lambda s: None, details=details)
        self.assertIn(GOOD_ISBN, details)
        with tempfile.TemporaryDirectory() as dd:
            (Path(dd) / "bookmeter-details.json").write_text(json.dumps(details, ensure_ascii=False))
            cand = Candidate("吾輩は猫である", GOOD_ISBN, "読書メーターで話題", "https://bookmeter.com/books/1", "2026-12-14", 1)
            run({}, Path(dd), TODAY, fetch=fake_fetch, extra=[cand])
            picks = json.loads(next((Path(dd) / "2026-12-14").glob("picks*.json")).read_text())
        self.assertEqual(picks[0]["description"], "1度限りの大トリック! 劇中の殺人は真実か?")
        from pipeline.render import render_site
        out = render_site(picks, TODAY)
        self.assertIn("文庫 ｜ 306ページ ｜ 読書メーター登録20,180人", out)


class FeatureTests(unittest.TestCase):
    def test_feature_pages_and_sitemap(self):
        from pipeline import feature, render
        from pipeline.render import render_site, sitemap_xml
        fs = feature.load(Path(__file__).resolve().parent.parent / "config" / "features.json")
        self.assertTrue(fs)
        for f in fs:   # 載せるISBNはすべて正しい形（13桁・チェックディジット）
            for g in f["groups"]:
                for it in g["items"]:
                    if it["isbn"]:
                        d = [int(c) for c in it["isbn"]]
                        self.assertEqual(len(d), 13)
                        self.assertEqual(sum(x * (1 if i % 2 == 0 else 3) for i, x in enumerate(d)) % 10, 0, it)
        site = Path(tempfile.mkdtemp())
        feature.write(site, fs, "aff")
        page = (site / "special" / "akutagawa-naoki-176" / "index.html").read_text()
        self.assertIn("蒼羽さん事件", page)
        self.assertIn("application/ld+json", page)
        self.assertIn("/go/9784120060694/", page)
        self.assertTrue((site / "go" / "9784120060694" / "index.html").exists())
        self.assertIn("/special/akutagawa-naoki-176/", (site / "special" / "index.html").read_text())
        self.assertIn("/special/akutagawa-naoki-176/", render_site([], TODAY, "", fs))
        self.assertIn("https://bookselect.jp/special/honya-taisho-2027/", sitemap_xml(TODAY, {}, fs))

    def test_reprint_feature_notes_and_store_only(self):
        """復刊のまとめ: 本ごとのひとことを出し、書店限定の本は楽天へ案内しない。"""
        from pipeline import feature
        fs = [f for f in feature.load(Path(__file__).resolve().parent.parent / "config" / "features.json") if f["slug"] == "fukkan-2026"]
        site = Path(tempfile.mkdtemp())
        feature.write(site, fs, "aff")
        page = (site / "special" / "fukkan-2026" / "index.html").read_text()
        self.assertIn("将軍の死亡時刻と遺言の謎に", page)
        self.assertIn("/go/9784488183059/", page)
        self.assertIn("トオリヌケ キンシ", page)
        self.assertNotIn("/go/9784166305117/", page)
        self.assertFalse((site / "go" / "9784166305117").exists())
        self.assertNotIn('padding:0"></ul>', page)   # 本の無い見出しに空の一覧を出さない

    def test_headline_reads_as_one_sentence(self):
        """見出しは一文字ずつ飾るが、文としては元のまま読める。"""
        import re
        from pipeline.render import render_site
        h1 = re.search(r'<h1 class="hero-t" aria-label="(.*?)">(.*?)</h1>', render_site([], TODAY))
        self.assertEqual(h1.group(1), "みんなが夢中の本、のぞいてみない？")
        self.assertEqual(re.sub(r"<.*?>", "", h1.group(2)), h1.group(1))

    def test_icons_used_are_defined(self):
        """呼び出したアイコンの形が必ず入っている（名前の打ち間違いで空白にならない）。絵文字は使わない。"""
        import re
        from pipeline import feature, monthly, render
        fs = feature.load(Path(__file__).resolve().parent.parent / "config" / "features.json")
        book = {"title": "本", "isbn": "9784101215112", "evidence": ["読書メーターで言及（2026-12-19・1位）: https://bookmeter.com/"],
                "days": ["2026-12-19"]}
        render.SIDEBAR_FEATURES, render.SIDEBAR_MONTHS = fs, ["2026-12"]
        try:
            outs = [render.render_site([book, book], TODAY, "", fs), render.archive_page({}), render.book_page(book),
                    feature.index_page(fs), monthly.month_page("2026-12", [(1, book)]), *(feature.page(f) for f in fs)]
        finally:
            render.SIDEBAR_FEATURES, render.SIDEBAR_MONTHS = [], []
        for out in outs:
            used, defined = set(re.findall(r'href="#i-([^"]+)"', out)), set(re.findall(r'id="i-([^"]+)"', out))
            self.assertTrue(used)
            self.assertLessEqual(used, defined)
            self.assertNotRegex(out, "[📖🏆📚]")
        # 種類を決めていない新しい特集にも、アイコンが付く
        self.assertEqual(render._feature_icon({"slug": "new-one"}), "feature")

    def test_sidebar_on_every_page(self):
        from pipeline import feature, render
        from pipeline.render import archive_page, render_site
        fs = feature.load(Path(__file__).resolve().parent.parent / "config" / "features.json")
        render.SIDEBAR_FEATURES, render.SIDEBAR_MONTHS = fs, ["2026-12", "2026-11"]
        try:
            for out in (render_site([], TODAY, "", fs), archive_page({}), feature.index_page(fs)):
                self.assertIn('<div class="layout">', out)
                self.assertIn('<aside class="side"', out)
                self.assertIn(f'href="/special/{fs[0]["slug"]}/"', out.split('<aside', 1)[1])
                self.assertIn('href="/month/2026-12/"', out)
                # 広告表記はサイドバーの後ろ（ページの一番下）に1回だけ
                self.assertEqual(out.count("アフィリエイト広告"), 1)
                self.assertLess(out.index("<aside"), out.index('class="foot"'))
        finally:
            render.SIDEBAR_FEATURES, render.SIDEBAR_MONTHS = [], []

    def test_go_pages_are_rewritten_for_past_books(self):
        from pipeline.run_daily import write_go_pages
        site = Path(tempfile.mkdtemp())
        write_go_pages(site, {"9784101010014"}, "old.id")
        write_go_pages(site, {"9784101010014", "9784120060694"}, "new.id")
        for isbn in ("9784101010014", "9784120060694"):
            page = (site / "go" / isbn / "index.html").read_text()
            self.assertIn("/hgc/new.id/", page)
            self.assertNotIn("old.id", page)

    def test_verification_tag_and_book_jsonld(self):
        from pipeline import render
        b = {"isbn": "9784101010014", "title": "吾輩は猫である", "author": "夏目,漱石,1867-1916", "publisher": "新潮社",
             "evidence": []}
        self.assertNotIn("google-site-verification", render.book_page(b))
        render.SITE_VERIFICATION = "abc123"
        try:
            page = render.book_page(b)
        finally:
            render.SITE_VERIFICATION = ""
        self.assertIn('<meta name="google-site-verification" content="abc123">', page)
        self.assertIn('"@type": "Book"', page)
        self.assertIn('"isbn": "9784101010014"', page)
        self.assertIn('"name": "夏目漱石"', page)
        render.SITE_VERIFICATION = ["abc123", "def456"]   # 複数のアカウントで確認するとき
        try:
            page = render.book_page(b)
        finally:
            render.SITE_VERIFICATION = ""
        for code in ("abc123", "def456"):
            self.assertIn(f'<meta name="google-site-verification" content="{code}">', page)

    def test_history_list_pages(self):
        from pipeline import feature
        fs = {f["slug"]: f for f in feature.load(Path(__file__).resolve().parent.parent / "config" / "features.json")}
        h = feature.page(fs["honya-taisho-history"])
        self.assertIn("博士の愛した数式", h)
        self.assertIn("2026年（第23回）", h)
        self.assertGreaterEqual(len(fs["honya-taisho-history"]["groups"][0]["items"]), 23)   # 毎年4月に1作増える
        a = feature.page(fs["akutagawa-naoki-history"])
        self.assertIn("受賞作なし", a)
        self.assertIn("/special/akutagawa-naoki-176/", a)


class BookFactsTests(unittest.TestCase):
    CONFIG = Path(__file__).resolve().parent.parent / "config"

    def page(self, b, known=None, labels=None):
        import re
        from pipeline import render
        render.BOOK_FACTS, render.BOOK_LABELS = known or {}, labels or {}
        try:
            out = render.book_page(dict({"isbn": GOOD_ISBN, "publisher": "新潮社", "evidence": []}, **b))
        finally:
            render.BOOK_FACTS, render.BOOK_LABELS = {}, {}
        return re.search("<title>(.*?)</title>", out).group(1), out

    def test_title_uses_only_confirmed_words(self):
        """文庫・あらすじ・受賞・映像化は、確かめられた本の題名にだけ入る。"""
        t, out = self.page({"title": "火車", "author": "宮部,みゆき,1960-"})
        self.assertEqual(t, "『火車』宮部みゆき｜話題の理由と本の情報｜BOOK SELECT")
        for word in ("文庫", "受賞", "ドラマ", "映画"):
            self.assertNotIn(word, out.split("<main>")[1].split("</main>")[0])
        known = {GOOD_ISBN: {"facts": [{"word": "ドラマ化", "text": "2011年にドラマになりました。",
                                         "sources": [["新潮社", "https://www.shinchosha.co.jp/x"], ["悪い", "javascript:1"]]}]}}
        t, out = self.page({"title": "火車", "author": "宮部,みゆき,1960-", "description": "あ" * 120}, known,
                           {GOOD_ISBN: "新潮文庫"})
        self.assertEqual(t, "『火車』宮部みゆき（新潮文庫）のあらすじ｜ドラマ化｜BOOK SELECT")
        self.assertIn("2011年にドラマになりました。", out)
        self.assertIn("https://www.shinchosha.co.jp/x", out)
        self.assertNotIn("javascript:1", out)
        # 宣伝文だけの短い紹介や、企画の説明だけの本は「あらすじ」と書かない
        self.assertNotIn("あらすじ", self.page({"title": "本", "description": "あ" * 60})[0])
        self.assertNotIn("あらすじ", self.page({"title": "本", "description": "あ" * 300}, {GOOD_ISBN: {"synopsis": False}})[0])

    def test_first_author_formats(self):
        from pipeline.render import _first_author
        for raw, want in (("三浦／しをん", "三浦しをん"), ("夏目 漱石", "夏目漱石"), ("黒江,哲郎,1958- 藤田,直央,1972-", "黒江哲郎"),
                          ("ジョー・キャラハン 吉野弘人", "ジョー・キャラハン"), ("Keyes,Daniel,1927-2014 小尾,芙佐,1932-", "Daniel Keyes"),
                          ("夏目漱石／著", "夏目漱石"), ("乙一", "乙一"), ("", "")):
            self.assertEqual(_first_author(raw), want, raw)

    def test_labels_are_cached_and_never_stop_the_run(self):
        from pipeline import facts
        store = Path(tempfile.mkdtemp()) / "labels.json"
        calls = []
        def fetch(url):
            calls.append(url)
            return json.dumps([{"summary": {"isbn": GOOD_ISBN, "series": "朝日新書１０８１"}}, None])
        self.assertEqual(facts.labels({GOOD_ISBN}, store, fetch), {GOOD_ISBN: "朝日新書"})
        facts.labels({GOOD_ISBN}, store, fetch)
        self.assertEqual(len(calls), 1)
        def boom(url):
            raise OSError("x")
        self.assertEqual(facts.labels({GOOD_ISBN, "9784120060694"}, store, boom), {GOOD_ISBN: "朝日新書"})
        self.assertEqual(facts.clean_label("ハヤカワ文庫 NV"), "ハヤカワ文庫NV")
        self.assertEqual(facts.form({"publisher": "新潮文庫", "bookmeter": {"binding": "文庫"}}), "新潮文庫")
        self.assertEqual(facts.form({"bookmeter": {"binding": "ハードカバー"}}, "ジャンプコミックス"), "単行本")

    def test_config_facts_have_sources(self):
        from pipeline import facts
        known = facts.load(self.CONFIG / "book_facts.json")
        self.assertTrue(known)
        for isbn, v in known.items():
            self.assertTrue(isbn13_valid(isbn), isbn)
            for f in v["facts"]:
                self.assertTrue(f["word"] and f["text"].endswith("。") and f["sources"], isbn)
                for _, url in f["sources"]:
                    self.assertTrue(url.startswith("https://"), url)

    def test_prize_result_flows_into_feature_and_book_pages(self):
        """1/20の発表の反映：2作受賞・受賞作なしのどちらでも、特集と本のページが正しく出る。"""
        from pipeline import facts, feature, render
        def book(t, isbn):
            return {"title": t, "author": "著者", "where": "", "isbn": isbn, "book": "単行本"}
        aku = {"name": "芥川賞 候補作", "items": [{"title": "短編", "author": "著者", "where": "「新潮」12月号", "isbn": ""}]}
        nao = {"name": "直木賞 候補作", "items": [book("蒼羽さん事件", "9784120060694"), book("誰が首", "9784163921440"),
                                              book("残火", "9784488029531")]}
        last = {"name": "前回（第175回・2026年7月）の受賞作", "items": [dict(book("ゾンビ回収婦", "9784065441121"), where="芥川賞")]}
        f = {"slug": "akutagawa-naoki-176", "title": "第176回 芥川賞・直木賞", "lead": "l", "description": "d",
             "groups": [aku, nao, last]}
        self.assertIn("今読むべき候補作", render._hero_promo([f]))
        before = facts.prize_facts([f])
        self.assertEqual(before["9784120060694"][0]["word"], "第176回直木賞候補作")
        self.assertNotIn("9784065441121", before)   # 前回の受賞作は、今回の賞として扱わない
        nao["items"][0]["winner"] = nao["items"][1]["winner"] = True
        aku["items"].insert(0, {"title": "受賞作なし", "author": "", "isbn": "", "none": True})
        self.assertIn("受賞作の発表", render._hero_promo([f]))
        out = feature.page(f)
        self.assertEqual(out.count('<span class="stamp">受賞</span>'), 2)
        self.assertEqual(out.count("<h3>受賞作なし</h3>"), 1)
        self.assertNotIn("sitem=%E5%8F%97%E8%B3%9E%E4%BD%9C%E3%81%AA%E3%81%97", out)   # 「受賞作なし」を楽天で探させない
        after = facts.merge(facts.load(self.CONFIG / "book_facts.json"), facts.prize_facts([f]))
        self.assertEqual(after[nao["items"][0]["isbn"]]["facts"][0]["word"], "第176回直木賞受賞作")
        self.assertEqual(after[nao["items"][2]["isbn"]]["facts"][0]["word"], "第176回直木賞候補作")


class MonthlyTests(unittest.TestCase):
    def test_by_month_and_pages(self):
        from pipeline import monthly
        from pipeline.render import sitemap_xml
        a = {"isbn": "9784101010014", "title": "吾輩は猫である", "author": "夏目漱石", "evidence": [],
             "days": ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]}
        b = {"isbn": "9784000235037", "title": "こころ", "author": "夏目漱石", "evidence": [], "days": ["2026-12-05"]}
        m = monthly.by_month({"a": a, "b": b})
        self.assertEqual(list(m), ["2026-12", "2026-11"])
        self.assertEqual([(n, x["title"]) for n, x in m["2026-12"]], [(3, "吾輩は猫である"), (1, "こころ")])
        site = Path(tempfile.mkdtemp())
        months = monthly.write(site, {"a": a, "b": b})
        page = (site / "month" / "2026-12" / "index.html").read_text()
        self.assertIn("2026年12月に話題になった本", page)
        self.assertIn("1位（3日掲載）", page)
        self.assertIn("/month/2026-11/", page)
        self.assertIn("/month/2026-12/", (site / "month" / "index.html").read_text())
        sm = sitemap_xml(date(2026, 12, 19), {}, None, months)
        self.assertIn("https://bookselect.jp/month/2026-12/", sm)


class SalesImportTest(unittest.TestCase):
    CSV = '"期間別成果: 2026.12"\r\n\r\n発生日,成果報酬,クリック数,売上件数,売上金額\r\n合計,48,30,2,"1,980"\r\n2026-12-18,0,12,0,0\r\n2026-12-19,48,18,2,"1,980"\r\n'

    def test_parse_and_merge(self):
        from pipeline import sales
        rows = sales.parse_csv(self.CSV)
        self.assertEqual(sorted(rows), ["2026-12-18", "2026-12-19"])
        self.assertEqual(rows["2026-12-19"], {"date": "2026-12-19", "reward": 48, "clicks": 18, "orders": 2, "amount": 1980})
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "sales.json").write_text(json.dumps([{"date": "2026-11-30", "orders": 1, "amount": 500, "reward": 10},
                                                      {"date": "2026-12-19", "orders": 0, "amount": 0, "reward": 0}]))
            (d / "dl").mkdir()
            (d / "dl" / "bookselect-rakuten-2026-12.csv").write_text(self.CSV, encoding="cp932")
            self.assertEqual(sales.update(d, (str(d / "dl" / "bookselect-rakuten-*.csv"),)), 2)
            got = json.loads((d / "sales.json").read_text())
            self.assertEqual([r["date"] for r in got], ["2026-11-30", "2026-12-18", "2026-12-19"])
            self.assertEqual(got[-1]["amount"], 1980)

    def test_no_files_changes_nothing(self):
        from pipeline import sales
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(sales.update(Path(t), (t + "/none-*.csv",)), 0)
            self.assertFalse((Path(t) / "sales.json").exists())


class AutomatedVisitorTest(unittest.TestCase):
    """写真まで読み込む巡回プログラムは、大量のページを開くことで見分ける。"""

    def _line(self, ip, minute, path):
        return (f'{ip} - - [28/Dec/2026:{9 + minute // 60:02d}:{minute % 60:02d}:00 +0900] "GET {path} HTTP/1.1" '
                f'200 100 "-" "Mozilla/5.0"')

    def _run(self, gap, pages):
        from pipeline import access_report as ar
        lines = [self._line("9.9.9.9", 0, "/hero.jpg")]
        lines += [self._line("9.9.9.9", i * gap, f"/book/{i}/") for i in range(pages)]
        lines += [self._line("1.1.1.1", 0, "/hero.jpg"), self._line("1.1.1.1", 1, "/")]
        return ar.summarize(lines, date(2026, 12, 28))

    def test_fast_crawl_is_excluded(self):
        s = self._run(gap=0, pages=30)
        self.assertEqual((s["visitors"], s["views"], s["auto_visitors"], s["auto_views"]), (1, 1, 1, 30))

    def test_slow_crawl_over_the_day_is_excluded(self):
        s = self._run(gap=5, pages=80)
        self.assertEqual((s["visitors"], s["views"], s["auto_views"]), (1, 1, 80))

    def test_keen_reader_is_counted(self):
        s = self._run(gap=1, pages=15)
        self.assertEqual((s["visitors"], s["views"], s["auto_visitors"]), (2, 16, 0))

