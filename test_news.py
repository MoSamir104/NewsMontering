# Run offline checks with temporary files and simulated network responses.
import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock, patch

import filter as rules
import main

# Use production keywords with two fake feeds that share the same story.
KEYS = rules.prepare_keywords(rules.load_keywords())
FEEDS = [{"source": name, "group": "UK", "url": f"https://{name}.example/rss"}
         for name in ("a", "b")]
# Include one real match and one misleading substring in each response.
RSS = b"""<rss version="2.0"><channel><title>News</title><language>en</language>
<item><title>Egyptian news</title><link>https://example.com/news</link>
<pubDate>Sun, 13 Dec 2026 12:57:57 GMT</pubDate>
<description><![CDATA[<p>News</p>]]></description></item>
<item><title>Misrepresented</title><guid isPermaLink="false">2</guid></item>
</channel></rss>"""


# Exercise both the matching rules and the full collection workflow.
class NewsTests(unittest.TestCase):
    def test_topic_exclusions(self):
        keep = {"Title": "Egyptian trade", "Summary": '<a href="/football">News</a>'}
        rows = [keep, {"title": "Egypt wins FOOTBALL final"},
                {"Title": "مصر", "Summary": "افتتاح معرض فني"},
                {"Title": "Egyptian singer releases album"}]
        self.assertEqual([r["Title"] for r in rules.filter_articles(rows, KEYS)],
                         ["Egyptian trade"])

    @patch("main.requests.get", return_value=Mock(content=RSS, url="https://a.example"))
    def test_exclusion_preserves_archive(self, get):
        article = main.fetch_feed(FEEDS[0])[0]
        article["Summary"] = "Champions League"
        with closing(sqlite3.connect(":memory:")) as db:
            self.assertEqual(main.save_articles(db, [article], KEYS), [])
            self.assertEqual(db.execute("SELECT summary, matched_keywords FROM articles").fetchone(),
                             ("Champions League", '["egyptian"]'))

    def test_false_positives(self):
        # Reject keywords embedded in unrelated English and Arabic words.
        for title in ["misrepresented", "Misrata", "المصرف المركزي", "مصروف"]:
            self.assertFalse(rules.find_matches(title, KEYS))
        # Ignore mentions that exist only in links, attributes or scripts.
        self.assertIsNone(rules.filter_article({
            "Link": "https://egypt.example", "Summary":
            '<a href="/egypt">Other</a><script>Egypt</script><img alt="Egypt">'
        }, KEYS))

    def test_languages(self):
        # Cover attached prefixes, vowel marks and languages without spaces.
        for title in ["وبمِصْر", "للمصريين", "ממצרים", "访问埃及", "エジプトの",
                      "Égypte", "Египте", "Bank Misr", "Egypt’s"]:
            self.assertTrue(rules.find_matches(title, KEYS), title)
        # Lowercase input should keep its date without overlapping keyword hits.
        item = rules.filter_article({"title": "Egyptian", "published": "today"}, KEYS)
        self.assertEqual(item["matched_keywords"], ["egyptian"])
        self.assertEqual(item["Published"], "today")

    # Replace outbound requests while exercising the real RSS parser.
    @patch("main.requests.get")
    def test_concurrency_storage_and_export(self, get):
        # Both workers must reach the barrier to prove downloads overlap.
        barrier = Barrier(2)

        def fetch(url, **kwargs):
            # Fail within three seconds if collection accidentally becomes sequential.
            barrier.wait(timeout=3)
            return Mock(content=RSS, url=url)

        # Keep the test database and export away from the real project files.
        get.side_effect = fetch
        with TemporaryDirectory() as directory:
            root = Path(directory)
            feeds, db, output = [root / n for n in ("feeds", "db", "out")]
            feeds.write_text(json.dumps(FEEDS))
            # Repeat the same run to check that duplicate rows do not accumulate.
            with patch("sys.argv", ["main", "--feeds", str(feeds), "--database", str(db),
                                    "--workers", "2", "--output", str(output)]):
                main.main()
                main.main()
                # Shared links produce one cleaned result with original source metadata.
                rows = json.loads(output.read_text())
                self.assertEqual(len(rows), 1)
                # A custom output path must also relocate its recent companion.
                recent = json.loads((root / "out_last_3_days.json").read_text())
                self.assertEqual(recent, rules.recent_articles(rows))
                self.assertEqual(rows[0]["Summary"], "News")
                self.assertEqual(rows[0]["updated"], "")
                self.assertEqual(rows[0]["source_group"], "UK")
                self.assertIn("2026", rows[0]["Published"])
                # An empty run must leave the last successful export intact.
                get.side_effect = None
                get.return_value = Mock(content=b"<rss version='2.0'><channel/></rss>")
                with self.assertRaises(SystemExit):
                    main.main()
                self.assertEqual(json.loads(output.read_text()), rows)
            # SQLite should retain both raw entries for each of the two feeds.
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM articles").fetchone(), (4,))
                self.assertEqual(conn.execute(
                    "SELECT source, language, summary FROM articles "
                    "WHERE matched_keywords != '[]' ORDER BY source"
                ).fetchall(), [("a", "en", "<p>News</p>"), ("b", "en", "<p>News</p>")])

    # Simulate a timeout followed by a healthy response.
    @patch("main.requests.get", side_effect=[TimeoutError(), Mock(content=RSS, url="https://b.example")])
    def test_partial_failure(self, get):
        # Verify that the failure is logged and the second feed still returns entries.
        with self.assertLogs(level="ERROR"):
            self.assertEqual(len(main.collect_rss_articles(FEEDS, 1)), 2)

    def test_catalog(self):
        # Validate every configured record without contacting external publishers.
        from urllib.parse import urlsplit
        feeds = json.loads((main.ROOT / "rss_feeds.json").read_text(encoding="utf-8"))
        seen = set()
        for feed in feeds:
            # Identify the exact record when a future catalog edit breaks the format.
            with self.subTest(url=feed["url"]):
                self.assertTrue(feed["group"].strip() and feed["source"].strip())
                # Prevent domestic feeds from returning on later catalog imports.
                self.assertNotEqual(feed["group"].strip().upper(), "EG")
                self.assertFalse(main.is_egyptian_url(feed["url"]))
                parsed = urlsplit(feed["url"])
                self.assertIn(parsed.scheme, ("http", "https"))
                self.assertTrue(parsed.hostname)
                self.assertNotIn(feed["url"], seen)
                seen.add(feed["url"])

    @patch("main.collect_rss_articles", return_value=[])
    def test_group_selection(self, collect):
        # Stop before storage and inspect which feeds the CLI would download.
        with patch("sys.argv", ["main", "--groups", "jo"]):
            with self.assertRaisesRegex(SystemExit, "No entries"):
                main.main()
        # Lowercase group input should select only Jordanian feeds.
        selected = collect.call_args.args[0]
        self.assertEqual({feed["group"] for feed in selected}, {"JO"})

    @patch("main.requests.get")
    def test_external_coverage(self, get):
        # Keep foreign reporting about Egypt while dropping domestic publisher links.
        rss = b"""<rss version="2.0"><channel>
        <item><title>Egypt</title><link>https://news.example/egypt</link></item>
        <item><link>https://www.ahram.org.eg/news</link></item>
        <item><link>https://news.example/redirect</link>
        <source url="https://www.masrawy.com">Masrawy</source></item>
        </channel></rss>"""
        get.return_value = Mock(content=rss, url=FEEDS[0]["url"])
        rows = main.fetch_feed(FEEDS[0])
        self.assertEqual([row["Link"] for row in rows], ["https://news.example/egypt"])

    def test_recent_articles(self):
        # Different time zones may put a story on either side of the boundary.
        now = datetime(2026, 12, 18, 12, tzinfo=timezone.utc)
        boundary = {"Published": "Tue, 15 Dec 2026 14:00:00 +0200"}
        latest = {"Published": "2026-12-18T12:00:00Z"}
        middle = {"published": "2026-12-17T10:00:00"}
        rows = [boundary, latest, middle,
                {"Published": "2026-12-15T11:59:59Z"},
                {"Published": "2026-12-18T12:00:01Z"},
                {"Published": "invalid"}, {"updated": latest["Published"]}, {}]
        # Only valid publication dates inside the inclusive window count.
        self.assertEqual(rules.recent_articles(rows, now), [latest, middle, boundary])

    def test_feed_cleanup(self):
        # Use temporary catalogs so even a failing test leaves real feeds intact.
        import check_feeds
        with TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "rss_feeds.json"
            original = json.dumps(FEEDS).encode()
            catalog.write_bytes(original)
            with patch.object(check_feeds, "ROOT", root), patch.object(check_feeds, "CATALOG", catalog), \
                    patch("sys.argv", ["check_feeds", "--prune"]):
                # A network outage or temporary 404 must preserve both entries.
                for statuses in (["network_error", "network_error"], ["working", "404", "working"]):
                    with patch("check_feeds.check", side_effect=statuses):
                        check_feeds.main()
                    self.assertEqual(catalog.read_bytes(), original)

                # A repeated 410 removes only the missing URL and creates a backup.
                with patch("check_feeds.check", side_effect=lambda url:
                           "working" if url == FEEDS[0]["url"] else "410"):
                    check_feeds.main()
                self.assertEqual(json.loads(catalog.read_bytes()), FEEDS[:1])
                self.assertEqual(next(root.glob("*.bak")).read_bytes(), original)

    @patch("main.collect_rss_articles", return_value=[])
    def test_topic_selection(self, collect):
        # A combined country and topic selection should fetch each URL only once.
        with patch("sys.argv", ["main", "--groups", "yellow", "osint", "US"]):
            with self.assertRaisesRegex(SystemExit, "No entries"):
                main.main()
        feeds = collect.call_args.args[0]
        self.assertEqual(len(feeds), len({feed["url"] for feed in feeds}))
        self.assertTrue(any(f["group"] == "GB" and "YELLOW" in f.get("tags", []) for f in feeds))
        self.assertTrue({"US", "OSINT", "YELLOW"} <= {f["group"] for f in feeds})
