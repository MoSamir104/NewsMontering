"""Collect RSS feeds concurrently and save observations in SQLite."""
# Standard library tools for the CLI, concurrent downloads and local storage.
import argparse
import hashlib
import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urljoin, urlsplit

# Requests downloads bytes. Feedparser handles RSS and Atom formats.
import feedparser
import requests

import filter as article_filter

# Resolve defaults beside this file even when launched from another directory.
ROOT = Path(__file__).resolve().parent


# Some Egyptian publishers use international domains and appear in aggregators.
EGYPTIAN_DOMAINS = (
    "eg", "dostor.org", "almasryalyoum.com", "dailynewsegypt.com",
    "egyptianstreets.com", "madamasr.com", "masrawy.com", "vetogate.com",
)


def is_egyptian_url(url):
    # Match complete domain labels, including subdomains but excluding lookalikes.
    host = (urlsplit(url or "").hostname or "").rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in EGYPTIAN_DOMAINS)


def fetch_feed(info):
    # Each worker handles one feed and returns plain records to the main thread.
    url = info["url"]
    try:
        # Limit connection setup to 5 seconds and idle reads to 15 seconds.
        response = requests.get(url, timeout=(10, 30),
                                headers={"User-Agent": "RSSCollector/1.0"})
        response.raise_for_status()
        # Keep usable entries even when the parser reports malformed XML.
        feed = feedparser.parse(response.content)
        if feed.bozo:
            logging.warning("%s parse warning: %s", url, feed.bozo_exception)
        # Give all entries from this response the same UTC observation time.
        collected = datetime.now(timezone.utc).isoformat()
        articles = []
        # Resolve relative links against the final URL after redirects.
        for entry in feed.entries:
            link = urljoin(response.url, entry["link"]) if entry.get("link") else ""
            # Aggregator links can hide the publisher, so also inspect RSS source metadata.
            origin = entry.get("source") or {}
            publisher_url = origin.get("href") if isinstance(origin, dict) else None
            if is_egyptian_url(link) or is_egyptian_url(publisher_url):
                continue
            # Keep raw publisher text for SQLite. Only the JSON export is cleaned.
            articles.append({
                "source": info["source"],
                "source_group": info.get("group", ""),
                "feed_url": url,
                "language": entry.get("language") or feed.feed.get("language", ""),
                "collected_at": collected,
                "guid": entry.get("id", ""),
                "Title": entry.get("title", ""),
                "Link": link,
                "Published": entry.get("published", ""),
                # Bypass the feedparser fallback that substitutes the publication date.
                "updated": dict.get(entry, "updated", ""),
                "Summary": entry.get("summary", ""),
            })
        return articles
    # A broken source should not cancel downloads from other publishers.
    except Exception:
        logging.exception("Failed feed %s", url)
        return []


def collect_rss_articles(rss_feeds, workers=12):
    # Bound concurrent requests and preserve catalog order for duplicate links.
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [item for batch in pool.map(fetch_feed, rss_feeds) for item in batch]


def article_key(item):
    # Prefer links so edits to a headline do not create a new record.
    if item["Link"]:
        return "url:" + item["Link"]
    # Some feeds provide a stable entry identifier without a clickable URL.
    if item["guid"]:
        return "guid:" + item["guid"]
    # Without either identifier, identical content still deduplicates across runs.
    fields = [item["Title"], item["Published"], item["Summary"]]
    return "hash:" + hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def save_articles(db, articles, keywords, exclusions=None):
    if exclusions is None:
        exclusions = article_filter.load_exclusions()
    # Keep one export record per story while SQLite retains each feed observation.
    results = {}
    # Commit the batch together or roll back its writes if an insert fails.
    with db:
        # Scope identifiers to the feed because publishers may reuse GUIDs.
        db.execute("""
            CREATE TABLE IF NOT EXISTS articles (
                feed_url TEXT, article_key TEXT, source TEXT, source_group TEXT,
                language TEXT, guid TEXT, title TEXT, link TEXT, published TEXT, updated TEXT,
                summary TEXT, first_seen TEXT, last_seen TEXT,
                matched_keywords TEXT, PRIMARY KEY (feed_url, article_key)
            )
        """)
        # Store every entry, including those with an empty list of keyword matches.
        for item in articles:
            match = article_filter.match_egypt(item, keywords)
            # Reuse the same key on later runs so first_seen stays unchanged.
            key = article_key(item)
            db.execute("""
                -- Update the latest copy while preserving the first observation.
                INSERT INTO articles (
                    feed_url, article_key, source, source_group, language, guid,
                    title, link, published, updated, summary, first_seen, last_seen, matched_keywords
                ) VALUES (
                    :feed_url, :key, :source, :source_group, :language, :guid,
                    :Title, :Link, :Published, :updated, :Summary, :collected_at, :collected_at, :matches
                )
                ON CONFLICT(feed_url, article_key) DO UPDATE SET
                    source=excluded.source, source_group=excluded.source_group,
                    language=excluded.language, guid=excluded.guid, title=excluded.title,
                    link=excluded.link, published=excluded.published,
                    updated=excluded.updated, summary=excluded.summary,
                    last_seen=excluded.last_seen, matched_keywords=excluded.matched_keywords
            """, {**item, "key": key,
                  "matches": json.dumps(match["matched_keywords"] if match else [],
                                        ensure_ascii=False)})
            # For a shared URL, export the first matching feed in configuration order.
            if match and not article_filter.is_excluded(match, exclusions):
                identity = item["Link"] or (item["feed_url"], key)
                results.setdefault(identity, match)
    return list(results.values())


def write_json(path, rows):
    # Write beside the destination so replacement happens on the same filesystem.
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                            delete=False) as tmp:
        json.dump(rows, tmp, ensure_ascii=False, indent=2)
    # Publish only a complete JSON document.
    Path(tmp.name).replace(path)


def main():
    # Expose file paths so experiments can run separately from the main archive.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--feeds", type=Path, default=ROOT / "rss_feeds.json")
    parser.add_argument("--database", type=Path, default=ROOT / "news.sqlite3")
    parser.add_argument("--output", type=Path, default=ROOT / "related_articles.json")
    # Restrict large runs to selected country or topic codes when requested.
    parser.add_argument("--groups", nargs="+", type=str.upper, help="Example: JO SA AE")
    args = parser.parse_args()
    # Keep trial runs separate by deriving both filenames from --output.
    recent_path = args.output.with_name(args.output.stem + "_last_3_days.json")
    # Reject invalid pool sizes before making any network requests.
    if args.workers < 1:
        parser.error("--workers must be positive")
    # Load feed configuration and prepare keywords once per run.
    feeds = json.loads(args.feeds.read_text(encoding="utf-8"))
    # Apply the same external-source rule to custom catalogs.
    feeds = [feed for feed in feeds if feed.get("group", "").strip().upper() != "EG"
             and not is_egyptian_url(feed["url"])]
    if args.groups:
        # Optional topic tags keep a publisher selectable by its original country.
        requested = set(args.groups)
        def labels(feed):
            return {feed.get("group"), *feed.get("tags", [])}

        # Check both kinds of label so typos never silently narrow the run.
        unknown = requested.difference(*(labels(feed) for feed in feeds))
        if unknown:
            parser.error(f"Unknown groups: {sorted(unknown)}")
        # A feed matching both its country and topic is still downloaded once.
        feeds = [feed for feed in feeds if requested & labels(feed)]
    keywords = article_filter.prepare_keywords(article_filter.load_keywords())
    exclusions = article_filter.load_exclusions()
    # Finish network work before opening the SQLite write transaction.
    articles = collect_rss_articles(feeds, args.workers)
    # Protect the previous export during network outages or empty runs.
    if not articles:
        raise SystemExit("No entries collected. Previous results preserved.")
    # Close the connection explicitly after the transaction completes.
    with closing(sqlite3.connect(args.database)) as db:
        matches = save_articles(db, articles, keywords, exclusions)
    # Keep the full export and derive a separate rolling window from the same matches.
    recent = article_filter.recent_articles(matches)
    write_json(args.output, matches)
    write_json(recent_path, recent)
    print(f"Saved {len(recent)} articles from the last 72 hours to {recent_path}")
    print(f"Collected {len(articles)} entries. Saved {len(matches)} matches to {args.output}")


# Importing this module for tests must never start a collection.
if __name__ == "__main__":
    main()
