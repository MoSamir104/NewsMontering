"""Check the RSS catalog and optionally remove repeatedly missing endpoints."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import feedparser
import requests

from main import ROOT, write_json

CATALOG = ROOT / "rss_feeds.json"
MISSING = {"404", "410"}


def check(url):
    # Use the collector's user agent and timeout so results reflect its access.
    try:
        with requests.get(url, headers={"User-Agent": "RSSCollector/1.0"},
                          timeout=(5, 15), stream=True) as response:
            # A missing redirect target may be a temporary login or challenge page.
            if response.status_code != 200:
                prefix = "redirect_" if response.history else ""
                return prefix + str(response.status_code)
            # Never mark a feed for deletion based on malformed or empty XML.
            feed = feedparser.parse(response.content)
            if feed.entries:
                return "working"
            return "empty" if feed.version else "unrecognized"
    except requests.Timeout:
        return "timeout"
    except requests.RequestException:
        return "network_error"
    except Exception:
        return "parse_error"


def audit(feeds, workers):
    # Finish a full pass before retrying missing URLs, avoiding immediate retries.
    urls = [feed["url"] for feed in feeds]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        first = dict(zip(urls, pool.map(check, urls)))
        retry = [url for url in urls if first[url] in MISSING]
        second = dict(zip(retry, pool.map(check, retry)))

    # Require the same direct missing status twice. Keep all ambiguous failures.
    report = []
    for feed in feeds:
        url = feed["url"]
        confirmed = first[url] in MISSING and first[url] == second.get(url)
        report.append({**feed, "status": first[url], "retry": second.get(url),
                       "confirmed_missing": confirmed})
    return report


def main():
    # Default to reporting only. No changes to the archive or article exports.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune", action="store_true", help="Remove repeated direct 404/410 responses")
    args = parser.parse_args()
    original = CATALOG.read_bytes()
    feeds = json.loads(original)
    report = audit(feeds, 12)
    write_json(ROOT / "feed_health.json", report)
    print(dict(Counter(row["status"] for row in report)))

    # Guard against a captive portal or a shared network failure.
    missing = {row["url"] for row in report if row["confirmed_missing"]}
    print(f"Confirmed missing: {len(missing)}")
    if not args.prune or not missing:
        return
    if not any(row["status"] == "working" for row in report):
        raise SystemExit("No working feeds observed. Catalog unchanged.")
    if CATALOG.read_bytes() != original:
        raise SystemExit("Catalog changed during checks. Run again.")

    # Preserve the exact input before atomically replacing the active catalog.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = CATALOG.with_name(f"rss_feeds.{stamp}.bak")
    backup.write_bytes(original)
    write_json(CATALOG, [feed for feed in feeds if feed["url"] not in missing])
    print(f"Removed {len(missing)} feeds. Backup saved to {backup}")


if __name__ == "__main__":
    main()
