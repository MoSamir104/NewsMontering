"""Match Egypt references in visible RSS text."""
# Use Unicode normalization and HTML parsing without extra dependencies.
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path

# Find the editable keyword list relative to this module.
KEYWORDS_FILE = Path(__file__).with_name("egypt_keywords.json")
EXCLUDED_FILE = Path(__file__).with_name("excluded_keywords.json")


def load_keywords(filename=KEYWORDS_FILE):
    # Read UTF-8 so all language variants survive loading.
    return json.loads(Path(filename).read_text(encoding="utf-8"))["keywords"]


# HTMLParser sends markup and text to separate callbacks. Ignore attributes.
class VisibleText(HTMLParser):
    def __init__(self):
        # Start each field with its own buffer and visibility state.
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        # Skip embedded code and styles until the corresponding closing tag.
        if tag in ("script", "style"):
            self.hidden = True
        # Separate blocks but allow inline formatting inside a single word.
        if tag in ("p", "br", "li", "div", "hr"):
            self.parts.append(" ")

    # Resume visible text after hidden sections and separate closing blocks.
    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False
        if tag in ("p", "li", "div"):
            self.parts.append(" ")

    def handle_data(self, data):
        # Only text outside script and style blocks can trigger matches.
        if not self.hidden:
            self.parts.append(data)


def visible_text(value):
    # Flush the parser before collapsing whitespace in the collected text.
    parser = VisibleText()
    parser.feed(value or "")
    parser.close()
    return " ".join("".join(parser.parts).split())


def normalize_text(text):
    # Apply the same Unicode and case rules to both articles and keywords.
    text = unicodedata.normalize("NFKC", text or "").casefold()
    # Remove Arabic vowel marks, elongation and Hebrew pointing.
    text = re.sub(r"[\u0640\u064b-\u065f\u0670\u0591-\u05bd\u05c1\u05c2]", "", text)
    return " ".join(text.split())


def prepare_keywords(keywords):
    # Remove blank and duplicate terms and keep the output order stable.
    return sorted(set(map(normalize_text, keywords)) - {""})


# Reuse compiled expressions across articles in the same collection run.
@lru_cache(maxsize=512)
def keyword_pattern(keyword):
    # Treat characters in the JSON file as literal text, never regex syntax.
    word = re.escape(keyword)
    # East Asian text can join names directly to adjacent words or particles.
    if re.search(r"[一-鿿ァ-ヿ가-힣]", keyword):
        return re.compile(word)
    # Most languages require whole words without attached prefixes.
    prefix = ""
    # Allow Arabic conjunctions and prepositions attached to the word.
    if re.match(r"[\u0600-\u06ff]", keyword):
        prefix = r"[وف]?[بكل]?"
        # Account for the contraction of ل and ال in forms like للمصريين.
        if keyword.startswith("ال"):
            word = "(?:ال|لل)" + word[2:]
    # Allow common Hebrew prefixes, for example the initial מ in ממצרים.
    elif re.match(r"[א-ת]", keyword):
        prefix = r"ו?[בכלמש]?ה?"
    # Bound both ends so Misr cannot match Misrata or misrepresented.
    return re.compile(r"(?<!\w)" + prefix + word + r"(?!\w)")


def find_matches(text, keywords):
    # Normalize the article once before checking all prepared patterns.
    text = normalize_text(text)
    return [key for key in keywords if keyword_pattern(key).search(text)]


def load_exclusions():
    groups = json.loads(EXCLUDED_FILE.read_text(encoding="utf-8"))
    if not isinstance(groups, dict) or not all(
        isinstance(terms, list) and all(isinstance(term, str) for term in terms)
        for terms in groups.values()
    ):
        raise ValueError("excluded_keywords.json must map categories to lists of strings")
    return prepare_keywords(term for terms in groups.values() for term in terms)


def is_excluded(match, exclusions):
    # Keep phrase matches within a single cleaned field.
    for field in ("Title", "Summary"):
        text = normalize_text(match[field])
        if any(keyword_pattern(term).search(text) for term in exclusions):
            return True
    return False


def match_egypt(article, keywords):
    # Accept old JSON exports as well as lowercase feed records.
    row = {k.lower(): v for k, v in article.items()}
    # Search only visible text to exclude incidental mentions in URLs.
    title = visible_text(row.get("title"))
    summary = visible_text(row.get("summary"))
    matches = find_matches(f"{title} {summary}", keywords)
    # Use None to distinguish a rejected article from an export record.
    if not matches:
        return None
    # Preserve extra metadata while standardizing the four legacy field names.
    return {
        **{k: v for k, v in article.items()
           if k.lower() not in {"title", "summary", "link", "published"}},
        "Title": title,
        "Summary": summary,
        "Link": row.get("link") or row.get("url", ""),
        "Published": row.get("published", ""),
        "matched": True,
        "country": "Egypt",
        "matched_keywords": matches,
    }


def filter_article(article, keywords, exclusions=None):
    match = match_egypt(article, keywords)
    if not match:
        return None
    if exclusions is None:
        exclusions = load_exclusions()
    return None if is_excluded(match, exclusions) else match


def filter_articles(articles, keywords):
    exclusions = load_exclusions()
    # Evaluate each article once and keep only successful matches.
    return [match for item in articles if (match := filter_article(item, keywords, exclusions))]


def publication_time(value):
    """Read ISO 8601 (Atom) or email-style (RSS) publication timestamps."""
    if not isinstance(value, str) or not value.strip():
        return None

    # Python 3.10 needs an explicit offset for ISO timestamps ending in Z.
    value = value.strip()
    try:
        iso = value[:-1] + "+00:00" if value.endswith("Z") else value
        stamp = datetime.fromisoformat(iso)
    except ValueError:
        # A malformed date should only exclude this entry from the recent export.
        try:
            stamp = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None

    # Assume UTC when the publisher omits a time zone.
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def recent_articles(articles, now=None):
    """Select the last 72 hours of published news, newest first."""
    # Use one reference time for the entire batch, including both endpoints.
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=3)
    recent = []
    for article in articles:
        # A recent edit or collection time does not make an old story new.
        published = publication_time(article.get("Published") or article.get("published"))
        if published is not None and cutoff <= published <= now:
            recent.append((published, article))

    # Sort by absolute time while keeping the publisher's original date string.
    recent.sort(key=lambda pair: pair[0], reverse=True)
    return [article for _, article in recent]
