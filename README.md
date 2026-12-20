# Egypt RSS collector

Use Python 3.10+ with the dependencies in requirements.txt.

```sh
python3 -m pip install -r requirements.txt
python3 -m unittest -v
python3 main.py --workers 12
```

Use --feeds, --database and --output to change the default paths. Each feed
in rss_feeds.json needs a source and url. The group is optional.

- news.sqlite3 stores all collected entries in articles, including nonmatches.
  The key is the feed URL plus article link, falling back to GUID or a hash
  of title, publication date and summary. Repeated observations update the
  latest fields and last_seen while preserving first_seen. Dates from feeds
  retain their original format. Collection timestamps are UTC.
- related_articles.json contains the latest run's matches with visible text.
  For duplicate links the first matching feed wins. A partial run replaces
  the export with available results. Zero collected entries leaves it intact.
- Matching uses egypt_keywords.json and visible titles and summaries.
  Any term from any category in excluded_keywords.json in either field
  removes the entry from both JSON exports. SQLite keeps the raw entry
  and its Egypt keyword matches. Use an empty array to disable a category.
  New keyword rules apply when articles are fetched again. Language comes
  from the entry or feed and may be empty. No full pages are downloaded.

## Working with the expanded feed list

The original 358 feeds come first. Another 1,262 HTTPS feeds came from
[vandenbroucke/rss-news-list](https://github.com/vandenbroucke/rss-news-list)
using its [CSV catalog](https://raw.githubusercontent.com/vandenbroucke/rss-news-list/master/data/news_list.csv).
The import converted three-letter country codes to two-letter groups, preferred
general and international news, and added up to three feeds per hostname.
Duplicate checks ignored the scheme, leading www and trailing slash.
Several feeds may belong to one publisher. URL structure was checked offline.
Individual feeds may be unavailable, stale or redirect elsewhere.

The catalog targets coverage of Egypt by external publishers. Collection skips
EG feeds, Egyptian .eg domains and known domestic domains in EGYPTIAN_DOMAINS
in main.py. Aggregator entries are checked by link and publisher URL where
available. Hidden or unrecognized origins can still pass. Historical rows
remain in SQLite.

Run a smaller collection while developing. Use separate output paths because
a successful group run replaces the selected JSON export.

```sh
python3 main.py --groups JO --database trial.sqlite3 --output jordan.json
python3 main.py --groups JO SA AE --database trial.sqlite3 --output regional.json
```

To add a feed, append an object with group, source and url to the JSON array.
Use an uppercase group code, a descriptive publisher and section name, and
the RSS or Atom URL. JSON does not allow comments or trailing commas.
Run `python3 -m unittest -v` to check for duplicate URLs and missing fields.

## Code guide

- In main.py, fetch_feed maps publisher fields to article records.
  collect_rss_articles controls concurrency. Change article_key with care
  because changing identifiers can create duplicates in an existing database.
  save_articles handles SQLite updates and selects the JSON results.
- In filter.py, edit keyword_pattern for language-specific matching and
  VisibleText for HTML handling. Add terms in egypt_keywords.json.
- In test_news.py, add positive examples to test_languages and misleading
  matches to test_false_positives. The tests make no external requests.

## Last three days

Each successful collection also writes `related_articles_last_3_days.json`.
It contains the current run's matches published within the previous 72 hours,
newest first. The filter uses publication time, assumes UTC for dates without
a zone and skips missing, invalid or future dates. Updates and collection
times do not qualify. With `--output regional.json`, the companion file is
`regional_last_3_days.json`. A run with no collected entries preserves both files.

## Checking feed availability

Run `python3 check_feeds.py` for a report in `feed_health.json`.
Use `python3 check_feeds.py --prune` to check and remove feeds that return
the same direct HTTP 404 or 410 twice. The checker saves a timestamped
backup before changing the catalog. It keeps timeouts, network failures,
blocked requests, failed redirects and empty or unrecognized feeds.

## Tabloid and open-source intelligence coverage

Use YELLOW for tabloid and celebrity coverage and OSINT for open-source
investigations, verification and research blogs. These are editorial categories.
Assess each story individually. Both selections retain the Egypt keyword filter
and produce a companion export for the past 72 hours.

```sh
python3 main.py --groups YELLOW --output yellow.json
python3 main.py --groups OSINT --output osint.json
python3 main.py --groups YELLOW OSINT --output combined.json
```

An optional `"tags": ["YELLOW"]` on a feed adds it to a topic while preserving
its primary country group in SQLite and JSON. Selecting overlapping groups
downloads each catalog entry once. The default run includes both topics.

Feed references include [UK news feeds](https://hushread.com/blog/uk-news-rss-feeds),
[celebrity news](https://rss.feedspot.com/celebrity_gossip_rss_feeds/) and
[OSINT feeds](https://rss.feedspot.com/osint_rss_feeds/).
