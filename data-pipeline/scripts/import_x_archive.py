import argparse
import html
import json
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path

import yaml

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "../../"))
DEFAULT_OUTPUT_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "src", "content", "news")

YTD_PREFIX_RE = re.compile(r"^window\.YTD\.[^=]+=\s*")
URL_RE = re.compile(r"(https?://[^\s<>\"']+)")
TWEET_PART_RE = re.compile(r"(?:^|/)data/tweets(?:-part(\d+))?\.js$|^(?:tweets(?:-part(\d+))?\.js)$")
ACCOUNT_FILE_RE = re.compile(r"(?:^|/)data/account\.js$|^account\.js$")
MEDIA_URL_TEXT_RE = re.compile(r"(?:pic\.twitter\.com/|pic\.x\.com/)", re.IGNORECASE)


def detect_tweet_has_media(tweet: dict) -> bool:
    if not isinstance(tweet, dict):
        return False
    entities = tweet.get("entities") or {}
    extended_entities = tweet.get("extended_entities") or {}
    if (entities.get("media") or []) or (extended_entities.get("media") or []):
        return True
    raw_text = tweet.get("full_text") or tweet.get("text") or ""
    return bool(MEDIA_URL_TEXT_RE.search(raw_text))


def strip_ytd_prefix(raw_text: str) -> str:
    return YTD_PREFIX_RE.sub("", raw_text.strip(), count=1)


def load_json_from_ytd(raw_text: str):
    return json.loads(strip_ytd_prefix(raw_text))


def _part_sort_key(name: str) -> tuple[int, str]:
    match = re.search(r"tweets(?:-part(\d+))?\.js$", name)
    if match and match.group(1):
        return (int(match.group(1)), name)
    return (0, name)


def read_archive_files(input_path: str) -> tuple[dict | None, list[dict]]:
    """Read account metadata and tweet entries from a .zip archive, directory, or tweets.js."""
    path = Path(input_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Archive path not found: {path}")

    account_data = None
    tweet_payloads: list[dict] = []

    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            account_candidates = [n for n in names if ACCOUNT_FILE_RE.search(n.replace("\\", "/"))]
            if account_candidates:
                raw_account = zf.read(account_candidates[0]).decode("utf-8", errors="replace")
                parsed_account = load_json_from_ytd(raw_account)
                if isinstance(parsed_account, list) and parsed_account:
                    account_data = parsed_account[0].get("account", parsed_account[0])

            tweet_files = sorted(
                [n for n in names if TWEET_PART_RE.search(n.replace("\\", "/"))],
                key=_part_sort_key,
            )
            if not tweet_files:
                raise FileNotFoundError("No data/tweets.js or data/tweets-part*.js found inside zip.")

            for name in tweet_files:
                raw = zf.read(name).decode("utf-8", errors="replace")
                parsed = load_json_from_ytd(raw)
                if isinstance(parsed, list):
                    tweet_payloads.extend(parsed)
    elif path.is_file():
        raw = path.read_text(encoding="utf-8", errors="replace")
        parsed = load_json_from_ytd(raw)
        if isinstance(parsed, list):
            tweet_payloads.extend(parsed)
        sibling_account = path.parent / "account.js"
        if sibling_account.exists():
            parsed_account = load_json_from_ytd(sibling_account.read_text(encoding="utf-8", errors="replace"))
            if isinstance(parsed_account, list) and parsed_account:
                account_data = parsed_account[0].get("account", parsed_account[0])
    else:
        account_candidates = [
            p for p in path.rglob("account.js")
            if p.is_file() and (p.parent.name == "data" or p.parent == path)
        ]
        if account_candidates:
            parsed_account = load_json_from_ytd(account_candidates[0].read_text(encoding="utf-8", errors="replace"))
            if isinstance(parsed_account, list) and parsed_account:
                account_data = parsed_account[0].get("account", parsed_account[0])

        tweet_files = sorted(
            [
                p for p in path.rglob("tweets*.js")
                if p.is_file() and TWEET_PART_RE.search(str(p.relative_to(path)).replace("\\", "/"))
            ],
            key=lambda p: _part_sort_key(str(p)),
        )
        if not tweet_files:
            raise FileNotFoundError(f"No tweets.js or tweets-part*.js found in {path}")

        for tf in tweet_files:
            parsed = load_json_from_ytd(tf.read_text(encoding="utf-8", errors="replace"))
            if isinstance(parsed, list):
                tweet_payloads.extend(parsed)

    return account_data, tweet_payloads


def parse_created_at(created_at: str) -> datetime | None:
    if not created_at:
        return None
    try:
        return datetime.strptime(created_at, "%a %b %d %H:%M:%S %z %Y")
    except ValueError:
        return None


def clean_tweet_text(tweet: dict) -> str:
    text = tweet.get("full_text") or tweet.get("text") or ""
    entities = tweet.get("entities") or {}
    extended_entities = tweet.get("extended_entities") or {}

    # Replace t.co URLs with expanded URLs first
    for url_ent in entities.get("urls") or []:
        short_url = url_ent.get("url")
        expanded_url = url_ent.get("expanded_url") or url_ent.get("display_url")
        if short_url and expanded_url:
            text = text.replace(short_url, expanded_url)

    # Strip media t.co links (photos/videos attached to tweet)
    media_items = list(entities.get("media") or []) + list(extended_entities.get("media") or [])
    for media_ent in media_items:
        short_url = media_ent.get("url")
        if short_url:
            text = text.replace(short_url, "")

    text = html.unescape(text)
    text = re.sub(r"pic\.twitter\.com/\S+", "", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def format_blockquote_html(excerpt: str, author: str, handle: str, source_url: str, display_date: str) -> str:
    html_lines = []
    for line in excerpt.splitlines():
        escaped = html.escape(line, quote=False)

        def _linkify(match: re.Match) -> str:
            raw_url = match.group(1)
            trailing = ""
            url = raw_url
            while url and url[-1] in ".,;:!?)":
                trailing = url[-1] + trailing
                url = url[:-1]
            safe_href = html.escape(url, quote=True)
            return f'<a href="{safe_href}">{url}</a>{trailing}'

        html_lines.append(URL_RE.sub(_linkify, escaped))

    body_html = "<br>".join(html_lines)
    safe_author = html.escape(author, quote=False)
    safe_handle = html.escape(handle, quote=True)
    safe_source_url = html.escape(source_url, quote=True)
    safe_date = html.escape(display_date, quote=False)
    attribution = f"&mdash; {safe_author} (@{safe_handle})" if handle else f"&mdash; {safe_author}"

    return (
        f'<blockquote class="twitter-tweet">'
        f'<p lang="en" dir="ltr">{body_html}</p>'
        f'{attribution} <a href="{safe_source_url}">{safe_date}</a>'
        f"</blockquote>"
    )


def safe_int(val) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return 0


def percentile(sorted_values: list[int], pct: float) -> int:
    if not sorted_values:
        return 0
    idx = int(round((pct / 100.0) * (len(sorted_values) - 1)))
    idx = max(0, min(len(sorted_values) - 1, idx))
    return sorted_values[idx]


def parse_date_bound(date_str: str | None) -> str | None:
    if not date_str:
        return None
    datetime.strptime(date_str, "%Y-%m-%d")
    return date_str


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


def normalize_tweets(
    raw_entries: list[dict],
    author_handle: str,
    author_name: str,
    include_replies: bool,
    include_retweets: bool,
) -> tuple[list[dict], dict]:
    stats = {
        "total_raw": len(raw_entries),
        "excluded_retweets": 0,
        "excluded_replies": 0,
        "missing_id": 0,
    }
    posts = []
    seen_ids = set()

    for entry in raw_entries:
        tweet = entry.get("tweet", entry) if isinstance(entry, dict) else {}
        if not isinstance(tweet, dict):
            continue

        tweet_id = str(tweet.get("id_str") or tweet.get("id") or "").strip()
        if not tweet_id:
            stats["missing_id"] += 1
            continue
        if tweet_id in seen_ids:
            continue
        seen_ids.add(tweet_id)

        raw_text = tweet.get("full_text") or tweet.get("text") or ""
        is_rt = raw_text.startswith("RT @")
        is_reply = bool(tweet.get("in_reply_to_status_id_str") or tweet.get("in_reply_to_user_id_str"))

        if is_rt and not include_retweets:
            stats["excluded_retweets"] += 1
            continue
        if is_reply and not include_replies:
            stats["excluded_replies"] += 1
            continue

        dt = parse_created_at(str(tweet.get("created_at") or ""))
        if dt is not None:
            pub_date = dt.strftime("%Y-%m-%d")
            display_date = f"{dt.strftime('%B')} {dt.day}, {dt.year}"
        else:
            today = datetime.today()
            pub_date = today.strftime("%Y-%m-%d")
            display_date = f"{today.strftime('%B')} {today.day}, {today.year}"

        excerpt = clean_tweet_text(tweet)
        if not excerpt:
            continue

        single_line = re.sub(r"\s+", " ", excerpt).strip()
        description = f"{single_line[:157]}..." if len(single_line) > 160 else single_line
        source_url = (
            f"https://x.com/{author_handle}/status/{tweet_id}"
            if author_handle
            else f"https://x.com/i/web/status/{tweet_id}"
        )

        posts.append(
            {
                "id": tweet_id,
                "pubDate": pub_date,
                "displayDate": display_date,
                "author": author_name,
                "authorHandle": author_handle,
                "sourceUrl": source_url,
                "excerpt": excerpt,
                "description": description,
                "likes": safe_int(tweet.get("favorite_count")),
                "retweets": safe_int(tweet.get("retweet_count")),
                "hasMedia": detect_tweet_has_media(tweet),
            }
        )

    return posts, stats


def filter_and_rank(
    posts: list[dict],
    min_likes: int,
    min_retweets: int,
    since_date: str | None,
    until_date: str | None,
    top_n: int | None,
) -> list[dict]:
    filtered = []
    for post in posts:
        if post["likes"] < min_likes:
            continue
        if post["retweets"] < min_retweets:
            continue
        if since_date and post["pubDate"] < since_date:
            continue
        if until_date and post["pubDate"] > until_date:
            continue
        filtered.append(post)

    filtered.sort(key=lambda p: (p["likes"], p["retweets"], p["pubDate"]), reverse=True)
    if top_n is not None and top_n >= 0:
        filtered = filtered[:top_n]
    return filtered


def print_inspection(
    author_name: str,
    author_handle: str,
    raw_stats: dict,
    candidate_posts: list[dict],
    limit: int,
) -> None:
    print(f"Account: {author_name} (@{author_handle or 'unknown'})")
    print(
        f"Tweets: {raw_stats['total_raw']} total | "
        f"{raw_stats['excluded_retweets']} retweets excluded | "
        f"{raw_stats['excluded_replies']} replies excluded | "
        f"{len(candidate_posts)} matching posts"
    )

    if not candidate_posts:
        print("No posts matched the current filters.")
        return

    likes_sorted = sorted(p["likes"] for p in candidate_posts)
    rts_sorted = sorted(p["retweets"] for p in candidate_posts)
    print(
        f"Likes   stats: min={likes_sorted[0]} | median={percentile(likes_sorted, 50)} | "
        f"p75={percentile(likes_sorted, 75)} | p90={percentile(likes_sorted, 90)} | max={likes_sorted[-1]}"
    )
    print(
        f"Retweet stats: min={rts_sorted[0]} | median={percentile(rts_sorted, 50)} | "
        f"p75={percentile(rts_sorted, 75)} | p90={percentile(rts_sorted, 90)} | max={rts_sorted[-1]}"
    )

    thresholds = [5, 10, 25, 50, 100]
    counts = " | ".join(
        f">={t}: {sum(1 for p in candidate_posts if p['likes'] >= t)}" for t in thresholds
    )
    print(f"Like thresholds: {counts}")

    preview = candidate_posts[:limit]
    print(f"\nTop {len(preview)} posts:")
    print(f"{'Date':<10} | {'Likes':>5} | {'RTs':>4} | {'ID':<19} | Excerpt")
    print("-" * 105)
    for post in preview:
        snippet = re.sub(r"\s+", " ", post["excerpt"]).strip()
        if len(snippet) > 65:
            snippet = snippet[:62] + "..."
        print(f"{post['pubDate']:<10} | {post['likes']:>5} | {post['retweets']:>4} | {post['id']:<19} | {snippet}")


def write_post_markdown(post: dict, tags: list[str], output_dir: str, force: bool) -> str:
    filepath = os.path.join(output_dir, f"x-post-{post['id']}.md")
    if os.path.exists(filepath) and not force:
        return "skipped"

    existing = load_existing_frontmatter(filepath)
    author = post["author"]
    frontmatter = {
        "title": f"Post by {author}",
        "description": post["description"] or f"Post by {author}",
        "excerpt": post["excerpt"] or post["description"] or f"Post by {author}",
        "pubDate": post["pubDate"],
        "author": author,
        "authorHandle": post["authorHandle"],
        "postId": post["id"],
        "sourceUrl": post["sourceUrl"],
        "sourceName": "X",
        "likes": post["likes"],
        "retweets": post["retweets"],
        "hasMedia": bool(post.get("hasMedia", False)),
        "tags": tags,
        "draft": bool(existing.get("draft", False)),
    }

    blockquote = format_blockquote_html(
        excerpt=post["excerpt"],
        author=author,
        handle=post["authorHandle"],
        source_url=post["sourceUrl"],
        display_date=post["displayDate"],
    )

    yaml_block = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    content = (
        f"---\n{yaml_block}---\n\n"
        '<div class="whitespace-pre-wrap text-sm md:text-base font-sans">\n'
        f"{blockquote}\n"
        "</div>\n"
    )

    os.makedirs(output_dir, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return "written"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect or import posts from an official X Data Archive (.zip, folder, or tweets.js)."
    )
    parser.add_argument("--input", required=True, help="Path to X archive .zip, extracted directory, or tweets.js.")
    parser.add_argument("--handle", default=None, help="Override X handle (without @).")
    parser.add_argument("--author", default=None, help="Override display name.")
    parser.add_argument("--include-replies", action="store_true", help="Include reply posts.")
    parser.add_argument("--include-retweets", action="store_true", help="Include RT/@ reposts.")
    parser.add_argument("--min-likes", type=int, default=0, help="Minimum like count.")
    parser.add_argument("--min-retweets", type=int, default=0, help="Minimum retweet count.")
    parser.add_argument("--since", default=None, help="Earliest date YYYY-MM-DD (inclusive).")
    parser.add_argument("--until", default=None, help="Latest date YYYY-MM-DD (inclusive).")
    parser.add_argument("--top", type=int, default=None, help="Keep only top N posts sorted by likes/RTs/date.")
    parser.add_argument("--tags", default="X,News", help="Comma-separated tags (default: X,News).")
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Output directory for markdown files.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing x-post-{id}.md files.")
    parser.add_argument("--inspect", action="store_true", help="Analyze archive and print summary without writing files.")
    parser.add_argument("--limit", type=int, default=25, help="Rows to show in --inspect preview table.")
    args = parser.parse_args()

    since_date = parse_date_bound(args.since)
    until_date = parse_date_bound(args.until)
    tags = [t.strip() for t in args.tags.split(",") if t.strip()] or ["X", "News"]

    account_data, raw_entries = read_archive_files(args.input)
    detected_handle = str((account_data or {}).get("username") or "").lstrip("@").strip()
    detected_author = str((account_data or {}).get("accountDisplayName") or detected_handle or "Unknown").strip()

    author_handle = (args.handle or detected_handle).lstrip("@").strip()
    author_name = (args.author or detected_author).strip() or author_handle or "Unknown"

    posts, raw_stats = normalize_tweets(
        raw_entries=raw_entries,
        author_handle=author_handle,
        author_name=author_name,
        include_replies=args.include_replies,
        include_retweets=args.include_retweets,
    )
    ranked = filter_and_rank(
        posts=posts,
        min_likes=args.min_likes,
        min_retweets=args.min_retweets,
        since_date=since_date,
        until_date=until_date,
        top_n=args.top,
    )

    if args.inspect:
        print_inspection(author_name, author_handle, raw_stats, ranked, args.limit)
        return

    written = 0
    skipped = 0
    for post in ranked:
        result = write_post_markdown(post, tags, args.output_dir, args.force)
        if result == "written":
            written += 1
        else:
            skipped += 1

    print(
        f"Import complete for @{author_handle or 'unknown'}: "
        f"{written} written, {skipped} skipped (of {len(ranked)} matching posts)."
    )


if __name__ == "__main__":
    main()
