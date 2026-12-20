# Egypt RSS collector cheat sheet

Run these commands from the project folder with Python 3.10 or newer.

**For a trial run, set both `--database` and `--output`.** A group run can overwrite both default JSON exports. The database keeps earlier records.

## Quick start

```bash
# Install dependencies once in your Python environment
python3 -m pip install -r requirements.txt

# Run offline tests
python3 -m unittest -v

# Try Jordan with separate files
python3 main.py --groups JO --workers 4 --database trial.sqlite3 --output jordan.json

# Collect from all eligible sources using the default files
python3 main.py
```

The Jordan command writes `trial.sqlite3`, `jordan.json` and `jordan_last_3_days.json`. Repeating it updates the same files.

## All collector options

Combine any of these flags after `python3 main.py`.

| Option | Default | What it controls |
|---|---|---|
| `-h`, `--help` | Off | Show usage and exit without fetching feeds. |
| `--workers 6` | `12` | Maximum concurrent feed downloads. Use a positive integer. Use `1` for one at a time. |
| `--feeds custom.json` | `rss_feeds.json` | Use a different feed catalog for this run. Egyptian source exclusions still apply. |
| `--database trial.sqlite3` | `news.sqlite3` | Create or update this SQLite archive. |
| `--output news.json` | `related_articles.json` | Set the main JSON path. The companion file becomes `news_last_3_days.json` in the same folder. |
| `--groups JO SA AE` | All eligible feeds | Select feeds matching **any** listed group or tag. Separate codes with spaces. Unknown codes stop the run. |

Default paths are beside the scripts. Relative paths you supply start in your current directory. Create destination folders first.

## Choose sources

Groups select **which feeds to read**. The Egypt keyword filter applies to every selection. For example, `JO` looks for Egypt mentions in Jordanian feeds.

| Code | Coverage |
|---|---|
| `JO SA AE QA LB` | Jordan, Saudi Arabia, UAE, Qatar, Lebanon |
| `US GB FR DE IL` | United States, United Kingdom, France, Germany, Israel |
| `EU` | European coverage |
| `CYBER` | Cybersecurity news |
| `DEF` | Defense and military news |
| `GEO` | Foreign policy and geopolitics |
| `GOV` | Governments and international institutions |
| `TOPIC` | Topic searches, including Google News feeds |
| `OSINT` | Open-source investigations and verification |
| `YELLOW` | Tabloid and celebrity news |

```bash
# Combine countries and topics in one run
python3 main.py --groups JO SA AE OSINT DEF --database trial.sqlite3 --output regional.json

# Print every selectable group and tag in the default catalog, with feed counts
python3 -B - <<'PY'
from collections import Counter
import json
from main import ROOT, is_egyptian_url

feeds = json.loads((ROOT / "rss_feeds.json").read_text(encoding="utf-8"))
counts = Counter()
for feed in feeds:
    group = feed.get("group", "")
    if group.strip().upper() != "EG" and not is_egyptian_url(feed["url"]):
        counts.update({group, *feed.get("tags", [])} - {""})
for code, count in sorted(counts.items()):
    print(code, count)
PY
```

The CLI uppercases group arguments. Use `GB` for the UK. A feed selected through both a tag and its group downloads once and keeps its primary group in the results.

## Change the 72-hour window

There is no time-window CLI flag. In [filter.py](filter.py#L154), find this line inside `recent_articles()` and replace only the duration.

```python
cutoff = now - timedelta(days=3)
```

| Desired window | Duration to use |
|---|---|
| 6 hours | `timedelta(hours=6)` |
| 12 hours | `timedelta(hours=12)` |
| 24 hours | `timedelta(days=1)` |
| 48 hours | `timedelta(days=2)` |
| 72 hours | `timedelta(days=3)` |
| 7 days | `timedelta(days=7)` |
| 30 days | `timedelta(days=30)` |

The next collection applies the change to the companion export only. It uses the current run’s matches, so extending the window cannot recover older stories that have dropped out of the feeds.

To keep labels and tests consistent, update the filename suffix in [main.py](main.py#L165), the printed message in [main.py](main.py#L199), the `recent_articles()` description, the README and the date and filename expectations in [test_news.py](test_news.py).

**To try a different window without changing code or fetching feeds**, run this example against the existing export. It writes a separate file and measures the window from the current time.

```bash
python3 -B - <<'PY'
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from filter import publication_time

hours = 24
now = datetime.now(timezone.utc)
cutoff = now - timedelta(hours=hours)
rows = json.loads(Path("related_articles.json").read_text(encoding="utf-8"))
selected = []
for row in rows:
    stamp = publication_time(row.get("Published"))
    if stamp is not None and cutoff <= stamp <= now:
        selected.append((stamp, row))
selected.sort(key=lambda pair: pair[0], reverse=True)
out = Path(f"preview_{hours}h.json")
out.write_text(json.dumps([row for _, row in selected], ensure_ascii=False, indent=2), encoding="utf-8")
print(len(selected), "articles saved to", out)
PY
```

## Configure feeds and keywords

### Feed catalog

Save a JSON array like this as `custom.json` to try a single feed.

```json
[
  {
    "group": "US",
    "source": "NY Post",
    "url": "https://nypost.com/feed/",
    "tags": ["YELLOW"]
  }
]
```

```bash
python3 main.py --feeds custom.json --database trial.sqlite3 --output custom_results.json
```

- **Required** fields are `source` and `url`. Use the RSS or Atom URL.
- **Optional** fields are `group` and `tags`. Use uppercase codes and an array of strings for tags.
- To add a permanent source, append its object to [rss_feeds.json](rss_feeds.json). Avoid duplicate URLs, comments and trailing commas.
- The collector skips `EG` feeds and domains listed in `EGYPTIAN_DOMAINS` in [main.py](main.py), including `.eg`. It also checks article links and publisher URLs when available. Aggregators can hide the original publisher.

### Keyword matching

Edit the `keywords` array in [egypt_keywords.json](egypt_keywords.json). Keep existing terms you want to retain. One matching term is enough.

- The collector searches visible titles and summaries. It does not fetch full article pages.
- Terms are literal text. Matching normalizes case and Unicode, handles common Arabic and Hebrew prefixes and allows adjacent text for some East Asian scripts.
- New rules apply to entries fetched on subsequent runs. Historical rows stay unchanged until those entries are seen again.
- There is no `--keywords` flag. The file location comes from `KEYWORDS_FILE` in [filter.py](filter.py). Changing the JSON `country` field alone will leave the exported country label and Egyptian source exclusions unchanged.

### Exclude sports, entertainment and arts

Edit [excluded_keywords.json](excluded_keywords.json). One matching term in the visible title or summary removes an Egypt match from both JSON exports, even if the mention is incidental. Set a category to `[]` to disable it. Changes take effect on the next collection. SQLite keeps all accepted entries and their Egypt keyword matches.

## Read the results

| Default file | Contents |
|---|---|
| `news.sqlite3` | The `articles` table stores all accepted entries, including nonmatches. Repeat observations update the row and preserve `first_seen`. |
| `related_articles.json` | Matches from the latest successful collection, with cleaned text and `matched_keywords`. For identical links, the first matching feed in catalog order wins. |
| `related_articles_last_3_days.json` | Matches published within the rolling 72 hours, newest first. Both endpoints count. Dates without a timezone use UTC. Missing, invalid and future dates are skipped. |
| `feed_health.json` | Results from the last feed check, including initial status, retry status and whether a feed was confirmed missing. |

The archive identifies entries within each feed by link, then GUID, then a hash of title, publication date and summary. The same link can appear under several feeds in SQLite.

**If results look incomplete**, check the following.

- Zero collected entries preserves both previous exports. Collected entries with zero matches replace both exports with empty arrays.
- Partial success replaces both exports with available results. Use a separate output path for experiments.
- Recent results use `Published`. A recent update or collection time alone does not qualify.
- The collector and checker each set their own connection and idle-read timeouts in `requests.get(..., timeout=(5, 15))`, in seconds. Neither exposes a timeout flag.

## Check and maintain feeds

| Command | Effect |
|---|---|
| `python3 check_feeds.py -h` or `python3 check_feeds.py --help` | Show usage and exit. |
| `python3 check_feeds.py` | Check the default catalog and refresh `feed_health.json`. Keep the catalog unchanged. |
| `python3 check_feeds.py --prune` | Run a fresh check, back up the catalog and remove confirmed missing feeds if safeguards pass. |

**Pruning edits `rss_feeds.json`.** A feed must return the same direct HTTP 404 or 410 twice. The checker keeps redirects, timeouts, blocked requests, network errors and empty or unrecognized feeds. It skips removal if no feeds work or the catalog changes during the check. Backups use `rss_feeds.<UTC timestamp>.bak`.

The checker uses 12 workers and the default catalog. Collector flags such as `--feeds`, `--groups` and `--workers` apply only to `main.py`.
