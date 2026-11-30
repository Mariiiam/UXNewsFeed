import feedparser
from datetime import datetime, timedelta, timezone
#from google import genai
from bs4 import BeautifulSoup


ai_model = "gemini-4-hydrogen"

LOOKBACK_DAYS = 7 # amount of days the entries refresh
MAX_SUMMARY_CHARS = 300 # maximum length of a summary
MAX_PER_FEEDS = 5 # maximum number of feed entries that are used for the prompt

feeds = {
    "Android": "https://blog.google/rss/",
    "Android Developers": "https://developer.android.com/blog/atom.xml",
    "Google Labs": "https://blog.google/innovation-and-ai/models-and-research/google-labs/rss/",
    "Figma": "https://www.figma.com/release-notes/feed/atom.xml",
    "Apple": "https://www.apple.com/ca/newsroom/rss-feed.rss",
    "Apple Developers": "https://developer.apple.com/news/rss/news.rss",
    "Google Developers Tools": "https://blog.google/innovation-and-ai/technology/developers-tools/rss/"
}

"""Strip HTML tags and collapse whitespace, returning plain text."""
def html_to_text(html:str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    return " ".join(soup.get_text(separator=" ").split())

"""Return the entry's summary (or content as fallback) as plain text, or None."""
def get_summary(entry) -> str | None:
    detail = entry.get("summary_detail")
    if detail and detail.get("value"):
        return html_to_text(detail["value"])

    if entry.get("summary"):
        return html_to_text(entry.summary)
    
    content = entry.get("content")
    if content:
        return html_to_text(content[0].get("value", ""))
    
    return None

"""Fetch recent entries from multiple RSS/Atom feeds, newest first.

    Entries older than LOOKBACK_DAYS are dropped. Entries with no
    published or updated date are skipped, since their age can't be
    determined.
"""
def fetch_feeds(feed_sources: dict[str]) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    recent_entries = []
    count = 0
    
    for source_name, feed_url in feed_sources.items():
        parsed_feed = feedparser.parse(feed_url)

        for entry in parsed_feed.entries:
            parsed_date = entry.get("published_parsed") or entry.get("updated_parsed")
            if not parsed_date:
                continue
            
            entry_date = datetime(*parsed_date[:6], tzinfo=timezone.utc)
            if entry_date < cutoff:
                continue
            
            item = {
                "title": entry.get("title", ""),
                "tag": source_name,
                "link": entry.get("link", ""),
                "date": entry_date.isoformat(),
                "summary": get_summary(entry)
            }
            recent_entries.append(item)
    recent_entries.sort(key=lambda x: x["date"], reverse=True)
    return recent_entries

# def recommend_read(model: str, input:str) -> str:
#     client = genai.Client()

#     interaction = client.interactions.create(
#         model= model,
#         input = input
#     )

#     return interaction.output_text

def main():
    fetch_feeds(feeds)

if __name__ == "__main__":
    main()