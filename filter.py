"""
Egypt Multilingual News Filter
-------------------------------
Filters RSS/news articles and detects references to Egypt
using keywords in multiple languages.

The keywords are loaded from:
    egypt_keywords.json
"""

import json
import re
import unicodedata
from pathlib import Path


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

KEYWORDS_FILE = "egypt_keywords.json"


# ---------------------------------------------------------
# Load keywords
# ---------------------------------------------------------

def load_keywords(filename=KEYWORDS_FILE):
    """
    Load Egypt keywords from the JSON file.
    Expected JSON structure:

    {
        "country": "Egypt",
        "keywords": [
            "Egypt",
            "Egyptian",
            "مصر",
            "Égypte",
            "Ägypten",
            "מצרים"
        ]
    }
    """

    path = Path(filename)

    # Make sure the keyword file exists
    if not path.exists():
        raise FileNotFoundError(
            f"Keyword file not found: {filename}"
        )

    # UTF-8 is important because we are using
    # Arabic, Hebrew, Russian, Chinese, etc.
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    return data.get("keywords", [])


# ---------------------------------------------------------
# Normalize text
# ---------------------------------------------------------

def normalize_text(text):
    """
    Normalize text before searching.

    This helps with:
    - Upper/lower case differences
    - Unicode characters
    - Extra spaces
    """
    if not text:
        return ""
    # Unicode normalization
    text = unicodedata.normalize("NFKC", text)

    # Convert to lowercase.
    # casefold() works better than lower()
    # for multilingual text.
    text = text.casefold()

    # Replace multiple spaces/newlines/tabs
    # with a single space.
    text = re.sub(r"\s+", " ", text)

    return text.strip()
# ---------------------------------------------------------
# Prepare keywords
# ---------------------------------------------------------

def prepare_keywords(keywords):
    """
    Normalize all keywords once.

    Doing this once is faster than normalizing every
    keyword every time we process an article.
    """

    normalized_keywords = set()

    for keyword in keywords:
        normalized = normalize_text(keyword)
        if normalized:
            normalized_keywords.add(normalized)
    return sorted(normalized_keywords)
# ---------------------------------------------------------
# Find matching keywords
# ---------------------------------------------------------
def find_matches(text, keywords):
    """
    Search text for Egypt-related keywords.

    Returns all matched keywords.

    Example:

        text:
            "Egypt and Israel held talks in Cairo."

        result:
            ["egypt"]
    """
    normalized_text = normalize_text(text)
    matches = []
    for keyword in keywords:
        if keyword in normalized_text:
            matches.append(keyword)
    return matches
# ---------------------------------------------------------
# Check if text is related to Egypt
# ---------------------------------------------------------

def is_egypt_related(text, keywords):
    """
    Returns True if at least one Egypt keyword
    appears in the text.
    """
    return bool(find_matches(text, keywords))
# ---------------------------------------------------------
# Filter an RSS article
# ---------------------------------------------------------

def filter_article(article, keywords):
    """
    Check an RSS/news article.

    Expected article structure:

    {
        Title = article.get("Title", "")
        Link = article.get("Link", "")
        Published = article.get("Published", "")
        Summary = article.get("Summary", "")
    }

    The function searches Title, Summary and content.
    """

    Title = article.get("Title", "")
    Link = article.get("Link", "")
    Published = article.get("Published", "")
    Summary = article.get("Summary", "")
    # Combine everything we want to search.
    searchable_text = f"""
    {Title}
    {Link}
    {Summary}
    """
    matches = find_matches(searchable_text, keywords)

    # If no keywords were found, reject the article.
    if not matches:
        return None
    # Return useful information about the match.
    return {
        "matched": True,
        "country": "Egypt",
        "matched_keywords": matches,
        "Title": Title,
        "Summary": Summary,
        "Link": article.get("Link", "")
    }
# ---------------------------------------------------------
# Filter multiple RSS articles
# ---------------------------------------------------------
def filter_articles(articles, keywords):
    """
    Loop through a list of RSS articles and keep
    only articles related to Egypt.
    """
    results = []

    for article in articles:
        result = filter_article(article, keywords)
        if result:
            results.append(result)
    return results
# # ---------------------------------------------------------
# Main
# ---------------------------------------------------------

# if __name__ == "__main__":

#     # Load multilingual keywords.
#     raw_keywords = load_keywords()

#     # Normalize them once.
#     keywords = prepare_keywords(raw_keywords)

#     print(f"Loaded {len(keywords)} Egypt keywords.")

#     # -----------------------------------------------------
#     # Example RSS/news articles
#     # Replace these later with articles from your
#     # actual RSS collector.
#     # -----------------------------------------------------

#     articles = [

#         {
#             "Title": "Egypt announces new economic measures",
#             "Summary": "The Egyptian government announced new measures.",
#             "content": "",
#             "Link": "https://example.com/article1"
#         },

#         {
#             "Title": "أخبار جديدة من القاهرة",
#             "Summary": "الحكومة المصرية أعلنت عن قرارات جديدة",
#             "content": "",
#             "Link": "https://example.com/article2"
#         },
#         {
#             "Title": "",
#             "Summary": "",
#             "content": "",
#             "Link": ""
#         },

#         {
#             "Title": "European technology companies expand",
#             "Summary": "Several companies announced new products.",
#             "content": "",
#             "Link": "https://example.com/article3"
#         },

#         {
#             "Title": "Новости Египта",
#             "Summary": "Египет объявил о новых экономических мерах",
#             "content": "",
#             "Link": "https://example.com/article4"
#         },

#         {
#             "Title": "מצרים הודיעה על צעדים חדשים",
#             "Summary": "חדשות ממצרים",
#             "content": "",
#             "Link": "https://example.com/article5"
#         }
#     ]

#     # Filter articles.
#     matched_articles = filter_articles(
#         articles,
#         keywords)
# print(matched_articles)
