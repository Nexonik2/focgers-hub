import argparse
import html
import os
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import feedparser
import requests
import yaml

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "../../site-frontend"))
CONTENT_DIR = os.path.join(FRONTEND_DIR, "src/content/podcasts")
IMAGE_DIR = os.path.join(FRONTEND_DIR, "public/images/podcasts")

APPLE_PODCAST_ID = "1835304082"
DEFAULT_APPLE_URL = f"https://podcasts.apple.com/podcast/id{APPLE_PODCAST_ID}"
REQUEST_TIMEOUT = 15
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FocgersHub/1.0; +https://focgers.com)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

CHAPTER_LINE_REGEX = re.compile(
    r"^\s*\(?(\d{1,2}:\d{2}(?::\d{2})?)\)?(?:[\s\u00a0]*[-–—:][\s\u00a0]*|[\s\u00a0]+)(.+)$"
)


def parse_time_to_seconds(time_str: str) -> int:
    parts = [int(p) for p in time_str.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return 0


def clean_html_text(raw_html: str) -> str:
    """Convert block/break HTML tags to newlines, strip remaining tags, and unescape entities."""
    if not raw_html:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|li|h[1-6])>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\u00a0", " ")
    lines = [line.strip() for line in text.splitlines()]
    # Collapse runs of blank lines into at most one blank line
    cleaned_lines = []
    prev_blank = False
    for line in lines:
        if not line:
            if not prev_blank and cleaned_lines:
                cleaned_lines.append("")
            prev_blank = True
        else:
            cleaned_lines.append(line)
            prev_blank = False
    return "\n".join(cleaned_lines).strip()


def extract_chapters(summary: str) -> list[dict]:
    chapters = []
    seen = set()
    for line in summary.splitlines():
        match = CHAPTER_LINE_REGEX.match(line)
        if not match:
            continue
        label = match.group(1).strip()
        title = match.group(2).strip()
        timestamp = parse_time_to_seconds(label)
        if not title or timestamp in seen:
            continue
        seen.add(timestamp)
        chapters.append({"title": title, "timestamp": timestamp, "label": label})
    return chapters


def slugify_title(title: str) -> str:
    # Matches existing repo slugs to avoid duplicating files or breaking URLs.
    return "".join(c for c in title if c.isalpha() or c.isdigit() or c == " ").rstrip().replace(" ", "-").lower()


def load_existing_frontmatter(filepath: str) -> dict:
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        if not content.startswith("---\n"):
            return {}
        parts = content.split("---\n", 2)
        if len(parts) < 3:
            return {}
        data = yaml.safe_load(parts[1])
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"Warning: could not parse existing frontmatter in {filepath}: {exc}")
        return {}


def download_image(image_url: str, filename: str) -> str:
    os.makedirs(IMAGE_DIR, exist_ok=True)
    filepath = os.path.join(IMAGE_DIR, filename)
    if not os.path.exists(filepath):
        try:
            resp = requests.get(image_url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            with open(filepath, "wb") as handler:
                handler.write(resp.content)
        except Exception as exc:
            print(f"Warning: failed to download image {image_url}: {exc}")
            return ""
    return f"/images/podcasts/{filename}"


def resolve_feed_url(override_rss_url: str | None) -> tuple[str, str]:
    if override_rss_url:
        return override_rss_url, DEFAULT_APPLE_URL

    print("Locating Focgers Podcast via iTunes API...")
    itunes_api = f"https://itunes.apple.com/lookup?id={APPLE_PODCAST_ID}"
    response = requests.get(itunes_api, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    payload = response.json()

    if payload.get("resultCount", 0) == 0:
        raise RuntimeError(f"Podcast ID {APPLE_PODCAST_ID} not found via iTunes API.")

    result = payload["results"][0]
    feed_url = result["feedUrl"]
    apple_url = result.get("collectionViewUrl", DEFAULT_APPLE_URL).split("?")[0]
    return feed_url, apple_url


def fetch_podcasts(override_rss_url: str | None = None, dry_run: bool = False) -> None:
    os.makedirs(CONTENT_DIR, exist_ok=True)
    os.makedirs(IMAGE_DIR, exist_ok=True)

    feed_url, show_apple_url = resolve_feed_url(override_rss_url)
    print(f"Parsing RSS Feed: {feed_url}")
    feed_response = requests.get(feed_url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
    feed_response.raise_for_status()
    feed = feedparser.parse(feed_response.content)

    show_image_url = ""
    if hasattr(feed.feed, "image") and isinstance(feed.feed.image, dict):
        show_image_url = feed.feed.image.get("href", "") or ""
    elif hasattr(feed.feed, "image") and hasattr(feed.feed.image, "href"):
        show_image_url = feed.feed.image.href or ""

    parsed_entries = []
    for entry in feed.entries:
        if "published" in entry:
            try:
                dt = parsedate_to_datetime(entry.published)
            except Exception:
                dt = datetime.today()
        else:
            dt = datetime.today()
        parsed_entries.append((dt, entry))

    # Sort oldest -> newest so chronological episode numbers are deterministic (1..N)
    parsed_entries.sort(key=lambda item: item[0].timestamp())

    written = 0
    for idx, (dt, entry) in enumerate(parsed_entries, start=1):
        title = html.unescape(entry.get("title", "Unknown Title")).strip()
        pub_date = dt.strftime("%Y-%m-%d")

        audio_url = ""
        for link in entry.get("links", []):
            if link.get("type") == "audio/mpeg":
                audio_url = link.get("href", "")
                break

        raw_ep_num = entry.get("itunes_episode")
        try:
            episode_number = int(raw_ep_num) if raw_ep_num else idx
        except (TypeError, ValueError):
            episode_number = idx

        duration = str(entry.get("itunes_duration", "00:00:00"))
        raw_summary = entry.get("summary", "No summary available.")
        summary = clean_html_text(raw_summary)
        chapters = extract_chapters(summary)

        safe_title = slugify_title(title)
        md_filename = os.path.join(CONTENT_DIR, f"{safe_title}.md")
        existing = load_existing_frontmatter(md_filename)

        entry_image_url = (entry.get("image") or {}).get("href") or show_image_url
        local_image_path = existing.get("coverImage", "")
        if entry_image_url:
            if not show_image_url or entry_image_url == show_image_url:
                img_filename = "podcast_cover.jpg"
            else:
                ext = os.path.splitext(urlparse(entry_image_url).path)[1].lower()
                if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
                    ext = ".jpg"
                img_filename = f"{safe_title}-cover{ext}"
            if dry_run:
                local_image_path = f"/images/podcasts/{img_filename}"
            else:
                downloaded = download_image(entry_image_url, img_filename)
                if downloaded:
                    local_image_path = downloaded

        frontmatter = {
            "title": title,
            "episodeNumber": episode_number,
            "pubDate": pub_date,
            "audioUrl": audio_url,
            "duration": duration,
            "appleUrl": existing.get("appleUrl") or show_apple_url,
            "spotifyUrl": existing.get("spotifyUrl") or "",
            "youtubeUrl": existing.get("youtubeUrl") or "",
            "summary": summary,
            "coverImage": local_image_path,
            "chapters": chapters,
        }

        if dry_run:
            print(f"[DRY RUN] EP {episode_number}: {title} ({pub_date}, {len(chapters)} chapters)")
            written += 1
            continue

        yaml_block = yaml.safe_dump(frontmatter, default_flow_style=False, allow_unicode=True, sort_keys=False)
        content = f"---\n{yaml_block}---\n\n{summary}\n"

        with open(md_filename, "w", encoding="utf-8") as f:
            f.write(content)
        written += 1

    print(f"Pipeline Execution Complete. Synced {written} episodes.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Focgers podcast RSS episodes to Astro Markdown.")
    parser.add_argument("--rss-url", default=None, help="Override RSS feed URL instead of Apple lookup.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and print episodes without writing files.")
    args = parser.parse_args()
    fetch_podcasts(override_rss_url=args.rss_url, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
