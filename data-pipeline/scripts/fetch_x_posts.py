import argparse
import hashlib
import html
import os
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import feedparser
import requests
import yaml

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "../../"))
DEFAULT_SOURCES_FILE = os.path.join(PROJECT_ROOT, "data-pipeline", "sources", "x_posts.yaml")
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "src", "content", "news")
OEMBED_API = "https://publish.twitter.com/oembed"
REQUEST_TIMEOUT = 15

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FocgersHub/1.0; +https://focgers.com)"
}

X_STATUS_RE = re.compile(r"^https?://(?:www\.)?(?:x|twitter)\.com/[^/]+/status/(\d+)", re.IGNORECASE)
MEDIA_HTML_RE = re.compile(r"(?:pic\.twitter\.com/|pic\.x\.com/|<img\b|<video\b)", re.IGNORECASE)


def detect_has_media(raw_html: str) -> bool:
    if not raw_html:
        return False
    return bool(MEDIA_HTML_RE.search(raw_html))


def load_sources(sources_path: str) -> tuple[list[dict], list[dict]]:
    if not os.path.exists(sources_path):
        raise FileNotFoundError(f"Sources file not found: {sources_path}")

    with open(sources_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    if isinstance(raw, list):
        raw_posts = raw
        raw_feeds = []
    elif isinstance(raw, dict):
        raw_posts = raw.get("posts") or []
        raw_feeds = raw.get("rss_feeds") or []
    else:
        raise ValueError("x_posts.yaml must contain a list of URLs or a mapping with 'posts'/'rss_feeds'.")

    posts = []
    for entry in raw_posts:
        if isinstance(entry, str):
            url = entry.strip()
            tags = ["X", "News"]
        elif isinstance(entry, dict) and entry.get("url"):
            url = str(entry["url"]).strip()
            raw_tags = entry.get("tags")
            tags = (
                [str(t).strip() for t in raw_tags if str(t).strip()]
                if isinstance(raw_tags, list) and raw_tags
                else ["X", "News"]
            )
        else:
            continue
        if url:
            posts.append({"url": url, "tags": tags})

    rss_feeds = []
    for entry in raw_feeds:
        if isinstance(entry, str):
            url = entry.strip()
            tags = ["Curated", "News"]
            source_name = ""
        elif isinstance(entry, dict) and entry.get("url"):
            url = str(entry["url"]).strip()
            raw_tags = entry.get("tags")
            tags = (
                [str(t).strip() for t in raw_tags if str(t).strip()]
                if isinstance(raw_tags, list) and raw_tags
                else ["Curated", "News"]
            )
            source_name = str(entry.get("sourceName") or "").strip()
        else:
            continue
        if url:
            rss_feeds.append({"url": url, "tags": tags, "sourceName": source_name})

    return posts, rss_feeds


def canonicalize_url(url: str) -> str:
    return url.split("?")[0].split("#")[0].rstrip("/")


def extract_x_post_id(url: str) -> str | None:
    match = X_STATUS_RE.match(canonicalize_url(url))
    return match.group(1) if match else None


def extract_post_id(url: str) -> str:
    clean_url = canonicalize_url(url)
    return clean_url.split("/")[-1]


def fetch_x_embed(url: str) -> dict | None:
    try:
        response = requests.get(
            OEMBED_API,
            params={"url": url, "omit_script": "true"},
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        print(f"Error fetching oEmbed for {url}: {exc}")
        return None


def extract_true_date(post_id: str, raw_html: str) -> str:
    syndication_url = f"https://cdn.syndication.twimg.com/tweet-result?id={post_id}"
    try:
        res = requests.get(syndication_url, headers=HEADERS, timeout=10)
        if res.status_code == 200:
            data = res.json()
            created_at = data.get("created_at", "")
            if created_at:
                return created_at.split("T")[0]
    except Exception:
        pass

    date_matches = re.findall(r"<a[^>]*>([^<]+)</a>", raw_html)
    if date_matches:
        raw_date_str = date_matches[-1].strip()
        try:
            parsed_date = datetime.strptime(raw_date_str, "%B %d, %Y")
            return parsed_date.strftime("%Y-%m-%d")
        except ValueError:
            pass

    return datetime.today().strftime("%Y-%m-%d")


def extract_author_handle(data: dict, raw_html: str) -> str:
    author_url = data.get("author_url", "")
    if author_url:
        handle = urlparse(author_url).path.strip("/").split("/")[0]
        if handle:
            return handle.lstrip("@")
    match = re.search(r"\(@([A-Za-z0-9_]+)\)", raw_html)
    return match.group(1) if match else ""


def clean_html_to_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|li)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def extract_clean_excerpt(raw_html: str) -> str:
    p_match = re.search(r"<p[^>]*>(.*?)</p>", raw_html, flags=re.DOTALL | re.IGNORECASE)
    snippet_html = p_match.group(1) if p_match else raw_html
    snippet_html = re.sub(
        r'<a href="https://t\.co/[^"]*">pic\.twitter\.com/[^<]*</a>',
        "",
        snippet_html,
        flags=re.IGNORECASE,
    )
    text = clean_html_to_text(snippet_html)
    text = re.sub(r"pic\.twitter\.com/\S+", "", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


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
    except Exception:
        return {}


def create_markdown_file(source: dict, data: dict, filepath: str, output_dir: str) -> None:
    raw_url = source["url"]
    source_url = canonicalize_url(raw_url)
    post_id = extract_post_id(raw_url)
    raw_html = data.get("html", "")

    existing = load_existing_frontmatter(filepath)
    author = html.unescape(data.get("author_name", "Unknown")).strip()
    author_handle = extract_author_handle(data, raw_html)
    excerpt = extract_clean_excerpt(raw_html)
    single_line = re.sub(r"\s+", " ", excerpt).strip()
    description = f"{single_line[:157]}..." if len(single_line) > 160 else single_line
    real_date = extract_true_date(post_id, raw_html)
    has_media = detect_has_media(raw_html)

    clean_html_body = re.sub(
        r'<a href="https://t\.co/[^"]*">pic\.twitter\.com/[^<]*</a>',
        "",
        raw_html,
        flags=re.IGNORECASE,
    ).strip()

    frontmatter = {
        "title": f"Post by {author}",
        "description": description or f"Post by {author}",
        "excerpt": excerpt or description or f"Post by {author}",
        "pubDate": real_date,
        "author": author,
        "authorHandle": author_handle,
        "postId": post_id,
        "sourceUrl": source_url,
        "sourceName": "X",
        "hasMedia": has_media,
        "tags": source["tags"],
        "draft": bool(existing.get("draft", False)),
    }

    yaml_block = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    markdown_content = (
        f"---\n{yaml_block}---\n\n"
        '<div class="whitespace-pre-wrap text-sm md:text-base font-sans">\n'
        f"{clean_html_body}\n"
        "</div>\n"
    )

    os.makedirs(output_dir, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(markdown_content)
    print(f"Successfully compiled news feed item: {os.path.basename(filepath)}")


def parse_rss_entries(xml_bytes: bytes, feed_meta: dict) -> tuple[list[dict], list[dict]]:
    """Split RSS feed entries into X status sources and non-X curated items."""
    feed = feedparser.parse(xml_bytes)
    default_tags = feed_meta.get("tags") or ["Curated", "News"]
    feed_source_name = feed_meta.get("sourceName") or ""

    x_items = []
    other_items = []

    for entry in feed.entries:
        link = str(entry.get("link") or "").strip()
        if not link:
            continue
        canonical = canonicalize_url(link)
        x_post_id = extract_x_post_id(canonical)
        if x_post_id:
            x_tags = list(default_tags)
            if "X" not in x_tags:
                x_tags.insert(0, "X")
            x_items.append({"url": canonical, "post_id": x_post_id, "tags": x_tags})
            continue

        raw_title = entry.get("title") or canonical
        title = html.unescape(str(raw_title)).strip()
        raw_summary = entry.get("summary") or entry.get("description") or ""
        excerpt = clean_html_to_text(str(raw_summary))
        single_line = re.sub(r"\s+", " ", excerpt).strip()
        description = (
            f"{single_line[:157]}..." if len(single_line) > 160 else single_line
        ) or title

        if entry.get("published"):
            try:
                pub_date = parsedate_to_datetime(entry.published).strftime("%Y-%m-%d")
            except Exception:
                pub_date = datetime.today().strftime("%Y-%m-%d")
        else:
            pub_date = datetime.today().strftime("%Y-%m-%d")

        host = urlparse(canonical).netloc.removeprefix("www.")
        author = html.unescape(str(entry.get("author") or host or "Curated")).strip()
        source_name = feed_source_name or host or "Web"
        slug_hash = hashlib.sha1(canonical.encode("utf-8")).hexdigest()[:12]

        other_items.append(
            {
                "filename": f"rss-{slug_hash}.md",
                "title": title,
                "description": description,
                "excerpt": excerpt or title,
                "pubDate": pub_date,
                "author": author,
                "sourceUrl": canonical,
                "sourceName": source_name,
                "hasMedia": detect_has_media(str(raw_summary)),
                "tags": list(default_tags),
            }
        )

    return x_items, other_items


def write_rss_markdown_file(item: dict, output_dir: str, force: bool) -> bool:
    filepath = os.path.join(output_dir, item["filename"])
    if os.path.exists(filepath) and not force:
        print(f"Skipping existing RSS item {item['filename']} (use --force to refresh).")
        return False

    existing = load_existing_frontmatter(filepath)
    frontmatter = {
        "title": item["title"],
        "description": item["description"],
        "excerpt": item["excerpt"],
        "pubDate": item["pubDate"],
        "author": item["author"],
        "sourceUrl": item["sourceUrl"],
        "sourceName": item["sourceName"],
        "hasMedia": bool(item.get("hasMedia", False)),
        "tags": item["tags"],
        "draft": bool(existing.get("draft", False)),
    }

    safe_excerpt = html.escape(item["excerpt"], quote=False)
    safe_url = html.escape(item["sourceUrl"], quote=True)
    safe_source = html.escape(item["sourceName"], quote=False)
    yaml_block = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    markdown_content = (
        f"---\n{yaml_block}---\n\n"
        f'<p class="whitespace-pre-line mb-4">{safe_excerpt}</p>\n'
        f'<p><a href="{safe_url}" target="_blank" rel="noopener noreferrer">'
        f"Read full post on {safe_source} &nearr;</a></p>\n"
    )

    os.makedirs(output_dir, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(markdown_content)
    print(f"Successfully compiled RSS news item: {item['filename']}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch curated X posts (via oEmbed) and optional bookmark RSS feeds into Astro Markdown."
    )
    parser.add_argument("--sources", default=DEFAULT_SOURCES_FILE, help="Path to x_posts.yaml sources list.")
    parser.add_argument("--output-dir", default=OUTPUT_DIR, help="Output directory for markdown files.")
    parser.add_argument("--force", action="store_true", help="Re-fetch and overwrite existing post files.")
    args = parser.parse_args()

    posts, rss_feeds = load_sources(args.sources)
    print(f"Loaded {len(posts)} X post source(s) and {len(rss_feeds)} RSS feed(s) from {args.sources}")

    seen_x_ids = set()
    x_queue = []
    for source in posts:
        post_id = extract_post_id(source["url"])
        if post_id in seen_x_ids:
            continue
        seen_x_ids.add(post_id)
        x_queue.append({"url": source["url"], "post_id": post_id, "tags": source["tags"]})

    for feed_meta in rss_feeds:
        try:
            resp = requests.get(feed_meta["url"], headers=HEADERS, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            x_items, other_items = parse_rss_entries(resp.content, feed_meta)
        except Exception as exc:
            print(f"Error fetching RSS feed {feed_meta['url']}: {exc}")
            continue

        for item in x_items:
            if item["post_id"] in seen_x_ids:
                continue
            seen_x_ids.add(item["post_id"])
            x_queue.append(item)

        for item in other_items:
            write_rss_markdown_file(item, args.output_dir, args.force)

    for source in x_queue:
        post_id = source["post_id"]
        filepath = os.path.join(args.output_dir, f"x-post-{post_id}.md")
        if os.path.exists(filepath) and not args.force:
            print(f"Skipping existing post {post_id} (use --force to refresh).")
            continue

        embed_data = fetch_x_embed(source["url"])
        if embed_data:
            create_markdown_file(source, embed_data, filepath, args.output_dir)


if __name__ == "__main__":
    main()
