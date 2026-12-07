import feedparser
from datetime import datetime, timedelta, timezone
from google import genai
from google.genai import types
from bs4 import BeautifulSoup
from pathlib import Path
from dotenv import load_dotenv
import json

ai_model = "gemini-3.5-flash-lite"

load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

LOOKBACK_DAYS = 14 # amount of days the entries refresh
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

def html_to_text(html:str) -> str:
    """Strip HTML tags and collapse whitespace, returning plain text."""
    soup = BeautifulSoup(html, "html.parser")
    return " ".join(soup.get_text(separator=" ").split())

def get_summary(entry) -> str | None:
    """Return the entry's summary (or content as fallback) as plain text, or None."""
    detail = entry.get("summary_detail")
    if detail and detail.get("value"):
        return html_to_text(detail["value"])

    if entry.get("summary"):
        return html_to_text(entry.summary)
    
    content = entry.get("content")
    if content:
        return html_to_text(content[0].get("value", ""))
    
    return None

def shorten_text(text:str, max_chars: int = MAX_SUMMARY_CHARS) -> str:
    """Shortens text to max_chars, preferably to the end of a sentence."""
    if len(text) <= max_chars:
        return text

    cut = text[:max_chars]

    #Find the end of the last sentence
    last_end = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))

    if last_end > max_chars * 0.5:
        return cut[:last_end + 1]
    
    return cut.rsplit(" ", 1)[0] + "..."

def time_ago(iso_string: str) -> str:
    """Convert an ISO 8601 timestamp (with timezone) into a relative time string."""
    dt = datetime.fromisoformat(iso_string)
    seconds = int((datetime.now(timezone.utc) - dt).total_seconds())

    if seconds < 60:
        return "just now"

    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''} ago"

def fetch_feeds(feed_sources: dict[str, str]) -> list[dict]:
    """Fetch recent entries from multiple RSS/Atom feeds, newest first.

    Entries older than LOOKBACK_DAYS are dropped. Entries with no
    published or updated date are skipped, since their age can't be
    determined.

    Only MAX_PER_FEED entries per feed.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    all_entries = []
    
    for source_name, feed_url in feed_sources.items():
        parsed_feed = feedparser.parse(feed_url)
        recent_entries = []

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
                "date": time_ago(entry_date.isoformat()),
                "summary": shorten_text(get_summary(entry) or "")
            }
            recent_entries.append(item)
        
        recent_entries.sort(key=lambda x: x["date"], reverse=True)
        all_entries.extend(recent_entries[:MAX_PER_FEEDS])
    
    all_entries.sort(key=lambda x: x["date"], reverse=True)

    return all_entries

def build_entries_text(entries: list[dict]) -> str:
    """Converts entries list in text for the LLM input"""
    blocks = []
    for i, e in enumerate(entries, start=1):
        blocks.append(
            f"[{i}] {e['title']}\n"
            f"Source: {e['tag']}\n"
            f"Link: {e['link']}\n"
            f"Summary: {e['summary']}\n"
        )
    return "\n\n".join(blocks)

def build_prompt(entries: list[dict]) -> str:
    entries_text = build_entries_text(entries)
    return f"""You are an assistant for UX designers. Below, you will find recent blog posts from various sources.

    Tasks:
    Summarize the topics relevant to UX/UI design in 5 to 8 sentences in German.
    Select 2 to 3 entries as recommended reading. For each, provide the title, the link, and a one-sentence rationale.
    Important: 
    - Content from general sources is also of interest, provided it is relevant to UX. Do not automatically favor UX-specific sources.
    - Exclusively use titles and links from the list below. Do not make anything up.
    - Ignore content that has no connection to UX.
    Respond ONLY as JSON in this format:
    {{
    "summary": "...",
    "recommendations": [
        {{"title": "...", "link": "...", "reason": "..."}}
    ]
    }}

    Entries:
    {entries_text}
    """

def recommend_read(entries: list[dict]) -> dict | None:
    """Sends entries to Gemini and returns response as dictionary.
    Tries four attempts if server is currently unavailable. """
    client = genai.Client(
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(
                attempts=4
            )
        )
    )

    try:
        interaction = client.interactions.create(
            model=ai_model,
            input=build_prompt(entries),
            response_format={
                "type": "text",
                "mime_type": "application/json",
            }
        )
        return json.loads(interaction.output_text) #returns python dictionary
    
    except Exception as e:
        print(e)
        return None

def main():
    feed_entries = fetch_feeds(feeds)
    print(f"{len(feed_entries)} entries found.")

    if not feed_entries:
        print("No entries found.")
        return
    
    ai_result = recommend_read(feed_entries)

    output = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "entries": feed_entries,
        "ai": ai_result
    }
    
    with open("feed_result.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Saved in feed_result.json")

if __name__ == "__main__":
    main()