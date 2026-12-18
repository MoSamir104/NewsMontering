import json, feedparser, requests
import  filter as Filter



# Load RSS Sources
with open("rss_feeds.json", "r", encoding="utf-8") as file:
    rss_feeds = json.load(file)
# Output the total number of source we have in the mintor
print(f"Loaded {len(rss_feeds)} RSS feeds")



def collect_rss_articles(rss_feeds):
    """
    Iterate over RSS feeds and print each article's details.
    """
    collected = []
    for feed_info in rss_feeds:
        source = feed_info["source"]     # extracting the source from rss files
        url = feed_info["url"]           # extracting the url
        try:
            # make a request with a timeout so a slow RSS source doesn't hold up the collector
            response = requests.get(
                url,
                timeout=15,
                headers={"User-Agent": "RSSCollector/1.0"},
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)
            print(f"Found {len(feed.entries)} articles")
            # Loop over the RSS entries
            for article in feed.entries:
                title = article.get("title", "")
                link = article.get("link", "")
                published = article.get("published", "")
                summary = article.get("summary", "")
                # print("Title:", title)
                # print("Link:", link)
                # print("Published:", published)
                # print("Summary:", summary)
                # print("-" * 70)

                collected.append(
                    {
                        "Title": title,
                        "Link": link,
                        "Published": published,
                        "Summary": summary,
                    }
                )
        except requests.RequestException as error:
            print(f"HTTP ERROR [{source}]: {error}")
        except Exception as error:
            print(f"ERROR: {source}: {error}")
    return collected

# grepping keywords from the filter file
raw_keywords = Filter.load_keywords()
keywords = Filter.prepare_keywords(raw_keywords)

# Looping over news to filter which one is related to Egypt and with one is not 
news = collect_rss_articles(rss_feeds)
print(len(news))
related_articls = Filter.filter_articles(news, keywords)

# Save results so we never have to re-fetch just to look at them
with open("related_articles.json", "w", encoding="utf-8") as f:
    json.dump(related_articls, f, ensure_ascii=False, indent=2)

print(f"Saved {len(related_articls)} matched articles to related_articles.json")
