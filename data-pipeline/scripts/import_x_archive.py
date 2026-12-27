import argparse
import html
import json
import os
import re
import unicodedata
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import yaml

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "../../"))
DEFAULT_OUTPUT_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "src", "content", "news")
DEFAULT_ARTICLES_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "src", "content", "articles")
DEFAULT_ARTICLE_MEDIA_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "public", "media", "articles")

YTD_PREFIX_RE = re.compile(r"^window\.YTD\.[^=]+=\s*")
URL_RE = re.compile(r"(https?://[^\s<>\"']+)")
TWEET_PART_RE = re.compile(r"(?:^|/)data/tweets(?:-part(\d+))?\.js$|^(?:tweets(?:-part(\d+))?\.js)$")
ACCOUNT_FILE_RE = re.compile(r"(?:^|/)data/account\.js$|^account\.js$")
NOTE_TWEET_FILE_RE = re.compile(r"(?:^|/)data/note-tweet\.js$|^note-tweet\.js$")
ARTICLE_FILE_RE = re.compile(r"(?:^|/)data/article\.js$|^article\.js$")
ARTICLE_META_FILE_RE = re.compile(r"(?:^|/)data/article-metadata\.js$|^article-metadata\.js$")
ARTICLE_URL_RE = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/i/article/(\d+)\S*", re.IGNORECASE)
MEDIA_URL_TEXT_RE = re.compile(r"(?:pic\.twitter\.com/|pic\.x\.com/)", re.IGNORECASE)
VIDEO_EXT_RE = re.compile(r"\.(?:mp4|webm)(?:\?.*)?$", re.IGNORECASE)

ARTICLE_TOPIC_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("Realms & Eternum", re.compile(r"\brealms\b|\beternum\b|realms_gg|lootrealms|\bfrontier\b|\bblitz\b", re.IGNORECASE)),
    ("Starknet", re.compile(r"starknet|starkware", re.IGNORECASE)),
    ("Dojo", re.compile(r"\bdojo\b|ohayo_dojo", re.IGNORECASE)),
    ("Cambria", re.compile(r"\bcambria\b|playcambria", re.IGNORECASE)),
    ("Loot Survivor", re.compile(r"loot\s*survivor|lootsurvivor", re.IGNORECASE)),
    ("Gigaverse", re.compile(r"gigaverse|playgigaverse", re.IGNORECASE)),
    ("The Beacon", re.compile(r"\bthe\s+beacon\b|the_beacon_gg", re.IGNORECASE)),
    ("Citadel", re.compile(r"0xcitadel", re.IGNORECASE)),
    ("Proof of Play", re.compile(r"proof\s+of\s+play|pirate\s+nation", re.IGNORECASE)),
    ("Sui", re.compile(r"\bsui\b", re.IGNORECASE)),
    ("Dark Forest", re.compile(r"dark\s+forest", re.IGNORECASE)),
    ("Kamigotchi", re.compile(r"kamigotchi", re.IGNORECASE)),
    ("Jokers of Neon", re.compile(r"jokers\s+of\s+neon|jokers_of_neon", re.IGNORECASE)),
    ("POW!", re.compile(r"\bpow!|\bpow\b|pow_sn|\bart\s*/?\s*peace\b", re.IGNORECASE)),
    ("Ponziland", re.compile(r"ponziland|ponzidotland", re.IGNORECASE)),
    ("Nums", re.compile(r"\bnums\b|numsgg", re.IGNORECASE)),
    ("Asphodel", re.compile(r"\basphodel\b|asph0d37", re.IGNORECASE)),
    ("Game Economy", re.compile(r"game\s+econom(?:y|ies)|mmo\s+econom(?:y|ies)|onchain\s+econom(?:y|ies)|tokenomics", re.IGNORECASE)),
    ("AI Agents", re.compile(r"\bai\s+agents?\b", re.IGNORECASE)),
]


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


def _load_optional_ytd_from_zip(zf: zipfile.ZipFile, names: list[str], pattern: re.Pattern[str]):
    candidates = [n for n in names if pattern.search(n.replace("\\", "/"))]
    if not candidates:
        return None
    raw = zf.read(candidates[0]).decode("utf-8", errors="replace")
    return load_json_from_ytd(raw)


def _load_optional_ytd_from_dir(path: Path, filename: str):
    candidates = [
        p for p in path.rglob(filename)
        if p.is_file() and (p.parent.name == "data" or p.parent == path)
    ]
    if not candidates:
        return None
    return load_json_from_ytd(candidates[0].read_text(encoding="utf-8", errors="replace"))


def _load_optional_ytd_sibling(base_file: Path, filename: str):
    sibling = base_file.parent / filename
    if not sibling.exists():
        return None
    return load_json_from_ytd(sibling.read_text(encoding="utf-8", errors="replace"))


def read_archive_bundle(input_path: str) -> dict:
    """Read account metadata, tweets, optional note-tweets, and optional X articles from archive."""
    path = Path(input_path).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Archive path not found: {path}")

    account_data = None
    tweet_payloads: list[dict] = []
    note_payloads: list[dict] = []
    article_payloads: list[dict] = []
    article_meta_payloads: list[dict] = []

    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            parsed_account = _load_optional_ytd_from_zip(zf, names, ACCOUNT_FILE_RE)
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

            parsed_notes = _load_optional_ytd_from_zip(zf, names, NOTE_TWEET_FILE_RE)
            if isinstance(parsed_notes, list):
                note_payloads = parsed_notes

            parsed_articles = _load_optional_ytd_from_zip(zf, names, ARTICLE_FILE_RE)
            if isinstance(parsed_articles, list):
                article_payloads = parsed_articles

            parsed_article_meta = _load_optional_ytd_from_zip(zf, names, ARTICLE_META_FILE_RE)
            if isinstance(parsed_article_meta, list):
                article_meta_payloads = parsed_article_meta
    elif path.is_file():
        raw = path.read_text(encoding="utf-8", errors="replace")
        parsed = load_json_from_ytd(raw)
        if isinstance(parsed, list):
            tweet_payloads.extend(parsed)

        parsed_account = _load_optional_ytd_sibling(path, "account.js")
        if isinstance(parsed_account, list) and parsed_account:
            account_data = parsed_account[0].get("account", parsed_account[0])

        parsed_notes = _load_optional_ytd_sibling(path, "note-tweet.js")
        if isinstance(parsed_notes, list):
            note_payloads = parsed_notes

        parsed_articles = _load_optional_ytd_sibling(path, "article.js")
        if isinstance(parsed_articles, list):
            article_payloads = parsed_articles

        parsed_article_meta = _load_optional_ytd_sibling(path, "article-metadata.js")
        if isinstance(parsed_article_meta, list):
            article_meta_payloads = parsed_article_meta
    else:
        parsed_account = _load_optional_ytd_from_dir(path, "account.js")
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

        parsed_notes = _load_optional_ytd_from_dir(path, "note-tweet.js")
        if isinstance(parsed_notes, list):
            note_payloads = parsed_notes

        parsed_articles = _load_optional_ytd_from_dir(path, "article.js")
        if isinstance(parsed_articles, list):
            article_payloads = parsed_articles

        parsed_article_meta = _load_optional_ytd_from_dir(path, "article-metadata.js")
        if isinstance(parsed_article_meta, list):
            article_meta_payloads = parsed_article_meta

    return {
        "account": account_data,
        "tweets": tweet_payloads,
        "note_tweets": note_payloads,
        "articles": article_payloads,
        "article_metadata": article_meta_payloads,
    }


def read_archive_files(input_path: str) -> tuple[dict | None, list[dict]]:
    """Read account metadata and tweet entries from a .zip archive, directory, or tweets.js."""
    bundle = read_archive_bundle(input_path)
    return bundle["account"], bundle["tweets"]


def parse_created_at(created_at: str) -> datetime | None:
    if not created_at:
        return None
    try:
        return datetime.strptime(created_at, "%a %b %d %H:%M:%S %z %Y")
    except ValueError:
        return None


def parse_iso_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalize_prefix_text(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def parse_note_tweets(note_payloads: list[dict]) -> list[dict]:
    parsed = []
    for entry in note_payloads:
        nt = entry.get("noteTweet", entry) if isinstance(entry, dict) else {}
        if not isinstance(nt, dict):
            continue
        core = nt.get("core") or {}
        text = str(core.get("text") or "")
        if not text:
            continue
        created_dt = parse_iso_utc(nt.get("createdAt"))
        updated_dt = parse_iso_utc(nt.get("updatedAt")) or created_dt
        urls = []
        for u in core.get("urls") or []:
            if not isinstance(u, dict):
                continue
            short_url = u.get("shortUrl") or u.get("url")
            expanded_url = u.get("expandedUrl") or u.get("expanded_url") or u.get("displayUrl")
            if short_url and expanded_url:
                urls.append({"url": short_url, "expanded_url": expanded_url})
        parsed.append(
            {
                "id": str(nt.get("noteTweetId") or ""),
                "created_dt": created_dt,
                "updated_dt": updated_dt,
                "text": text,
                "norm_text": _normalize_prefix_text(text),
                "urls": urls,
            }
        )
    return parsed


def match_note_tweet(tweet_dt: datetime | None, raw_text: str, note_entries: list[dict]) -> dict | None:
    if not note_entries or not tweet_dt:
        return None

    norm_raw = _normalize_prefix_text(raw_text)
    prefix25 = norm_raw[:25]
    prefix35 = norm_raw[:35]

    close_candidates = []
    single_close_2s = []
    for note in note_entries:
        note_dt = note.get("created_dt")
        if not note_dt:
            continue
        delta = abs((note_dt - tweet_dt).total_seconds())
        if delta <= 10:
            norm_note = note["norm_text"]
            prefix_match = (
                len(prefix25) >= 15
                and (norm_note.startswith(prefix25) or norm_raw.startswith(norm_note[:25]))
            )
            if prefix_match:
                close_candidates.append((delta, note))
            elif delta <= 2 and len(note["text"]) >= len(raw_text) - 20:
                single_close_2s.append((delta, note))

    chosen = []
    if close_candidates:
        chosen = close_candidates
    elif len(single_close_2s) == 1:
        chosen = single_close_2s
    elif len(prefix35) >= 35:
        for note in note_entries:
            note_dt = note.get("created_dt")
            if not note_dt:
                continue
            delta = abs((note_dt - tweet_dt).total_seconds())
            if delta <= 3600 and note["norm_text"].startswith(prefix35):
                chosen.append((delta, note))

    if not chosen:
        return None

    # Prefer latest updatedAt, then closest createdAt delta
    chosen.sort(
        key=lambda pair: (
            pair[1]["updated_dt"].timestamp() if pair[1]["updated_dt"] else 0.0,
            -pair[0],
        ),
        reverse=True,
    )
    return chosen[0][1]


def clean_tweet_text(
    tweet: dict,
    override_text: str | None = None,
    extra_urls: list[dict] | None = None,
) -> str:
    text = override_text if override_text is not None else (tweet.get("full_text") or tweet.get("text") or "")
    entities = tweet.get("entities") or {}
    extended_entities = tweet.get("extended_entities") or {}

    # Replace t.co URLs with expanded URLs (note-tweet URLs + tweet entity URLs)
    url_entries = list(extra_urls or []) + list(entities.get("urls") or [])
    for url_ent in url_entries:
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
    text = re.sub(r"pic\.(?:twitter|x)\.com/\S+", "", text, flags=re.IGNORECASE)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def slugify_article_title(title: str, fallback_id: str) -> str:
    cleaned = (title or "").replace("'", "").replace("\u2019", "")
    normalized = unicodedata.normalize("NFKD", cleaned)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    slug = ascii_only.lower().replace("&", " ")
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    return slug or f"x-article-{fallback_id}"


def cache_article_video(media_url: str, media_dir: str, force: bool = False) -> str:
    """Download an X article mp4/webm locally so hotlink Referer checks never block playback."""
    parsed = urlparse(media_url)
    basename = os.path.basename(parsed.path)
    if not basename or not VIDEO_EXT_RE.search(basename):
        return media_url
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", basename)
    os.makedirs(media_dir, exist_ok=True)
    dest = os.path.join(media_dir, safe_name)
    public_url = f"/media/articles/{safe_name}"

    if os.path.exists(dest) and os.path.getsize(dest) > 0 and not force:
        return public_url

    req = urllib.request.Request(media_url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if resp.status == 200:
                data = resp.read()
                with open(dest, "wb") as f:
                    f.write(data)
                return public_url
            print(f"Warning: HTTP {resp.status} downloading article video {media_url}")
    except Exception as exc:
        print(f"Warning: failed to cache article video {media_url}: {exc}")
    return media_url


def truncate_on_word_boundary(text: str, max_len: int = 160) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if len(cleaned) <= max_len:
        return cleaned
    cutoff = max_len - 3
    trimmed = cleaned[:cutoff].rstrip()
    last_space = trimmed.rfind(" ")
    if last_space > cutoff // 2:
        trimmed = trimmed[:last_space].rstrip(" ,.;:-")
    return f"{trimmed}..."


def _wrap_styled_text(text: str, bold: bool, italic: bool) -> str:
    if not text or (not bold and not italic):
        return text
    leading_len = len(text) - len(text.lstrip())
    trailing_len = len(text) - len(text.rstrip())
    core_end = len(text) - trailing_len if trailing_len else len(text)
    leading = text[:leading_len]
    trailing = text[core_end:]
    core = text[leading_len:core_end]
    if not core:
        return text
    marker = "***" if (bold and italic) else ("**" if bold else "*")
    return f"{leading}{marker}{core}{marker}{trailing}"


def render_article_block_text(block: dict) -> str:
    """Render a Draft.js block's text using Python Unicode code-point indices."""
    text = str(block.get("text") or "")
    if not text:
        return ""
    n = len(text)

    bold_mask = [False] * n
    italic_mask = [False] * n
    for sr in block.get("inlineStyleRanges") or []:
        style_obj = sr.get("style")
        style_name = style_obj.get("name") if isinstance(style_obj, dict) else str(style_obj or "")
        style_name = str(style_name).lower()
        fi = max(0, min(n, safe_int(sr.get("fromIndex"))))
        ti = max(fi, min(n, safe_int(sr.get("toIndex"))))
        if "bold" in style_name:
            for i in range(fi, ti):
                bold_mask[i] = True
        if "italic" in style_name:
            for i in range(fi, ti):
                italic_mask[i] = True

    data = block.get("data") or {}
    tokens: list[tuple[int, int, str]] = []
    occupied = [False] * n

    # URLs take priority over mentions
    for u in data.get("urls") or []:
        url = str(u.get("url") or "").strip()
        if not url:
            continue
        fi = max(0, min(n, safe_int(u.get("fromIndex"))))
        ti = max(fi, min(n, safe_int(u.get("toIndex"))))
        if ti <= fi:
            continue
        label = text[fi:ti].strip() or url
        tokens.append((fi, ti, f"[{label}]({url})"))
        for i in range(fi, ti):
            occupied[i] = True

    for m in data.get("mentions") or []:
        screen_name = str(m.get("screenName") or "").lstrip("@").strip()
        if not screen_name:
            continue
        fi = max(0, min(n, safe_int(m.get("fromIndex"))))
        ti = max(fi, min(n, safe_int(m.get("toIndex"))))
        if ti <= fi or any(occupied[i] for i in range(fi, ti)):
            continue
        tokens.append((fi, ti, f"[@{screen_name}](https://x.com/{screen_name})"))
        for i in range(fi, ti):
            occupied[i] = True

    tokens.sort(key=lambda item: item[0])

    parts: list[str] = []
    cursor = 0

    def _emit_plain(start: int, end: int) -> None:
        if end <= start:
            return
        run_start = start
        cur_b = bold_mask[start]
        cur_i = italic_mask[start]
        for idx in range(start + 1, end):
            if bold_mask[idx] != cur_b or italic_mask[idx] != cur_i:
                parts.append(_wrap_styled_text(text[run_start:idx], cur_b, cur_i))
                run_start = idx
                cur_b = bold_mask[idx]
                cur_i = italic_mask[idx]
        parts.append(_wrap_styled_text(text[run_start:end], cur_b, cur_i))

    for fi, ti, md_token in tokens:
        _emit_plain(cursor, fi)
        span_len = ti - fi
        bold_count = sum(1 for i in range(fi, ti) if bold_mask[i])
        italic_count = sum(1 for i in range(fi, ti) if italic_mask[i])
        all_bold = bold_count > span_len / 2
        all_italic = italic_count > span_len / 2
        parts.append(_wrap_styled_text(md_token, all_bold, all_italic))
        cursor = ti

    _emit_plain(cursor, n)
    rendered = "".join(parts)
    rendered = re.sub(r" {2,}", " ", rendered).strip()
    return rendered


def render_article_markdown(
    blocks: list[dict],
    article_media_dir: str | None = None,
    force_media: bool = False,
) -> str:
    sections: list[str] = []
    list_kind: str | None = None
    list_items: list[str] = []

    def _flush_list() -> None:
        nonlocal list_kind, list_items
        if list_items:
            sections.append("\n".join(list_items))
        list_kind = None
        list_items = []

    for block in blocks:
        btype_obj = block.get("type")
        btype = btype_obj.get("name") if isinstance(btype_obj, dict) else str(btype_obj or "Paragraph")

        if btype == "UnorderedList":
            rendered = render_article_block_text(block)
            if not rendered:
                continue
            if list_kind != "ul":
                _flush_list()
                list_kind = "ul"
            list_items.append(f"- {rendered}")
            continue

        if btype == "OrderedList":
            rendered = render_article_block_text(block)
            if not rendered:
                continue
            if list_kind != "ol":
                _flush_list()
                list_kind = "ol"
            list_items.append(f"{len(list_items) + 1}. {rendered}")
            continue

        _flush_list()

        if btype == "Atomic":
            for er in block.get("entityRanges") or []:
                ent = er.get("entity") or {}
                et_obj = ent.get("type")
                et = et_obj.get("name") if isinstance(et_obj, dict) else str(et_obj or "")
                if et != "Media":
                    continue
                data = ent.get("data") or {}
                caption = str(data.get("caption") or "").strip()
                safe_caption = html.escape(caption, quote=False)
                safe_alt = html.escape(caption or "Article illustration", quote=True)
                figcaption = (
                    f'\n<figcaption class="font-mono text-xs text-slate-600 mt-2 text-center">{safe_caption}</figcaption>'
                    if caption
                    else ""
                )
                for raw_url in data.get("mediaItems") or []:
                    media_url = str(raw_url or "").strip()
                    if not media_url:
                        continue
                    if VIDEO_EXT_RE.search(media_url):
                        resolved_url = (
                            cache_article_video(media_url, article_media_dir, force=force_media)
                            if article_media_dir
                            else media_url
                        )
                        safe_url = html.escape(resolved_url, quote=True)
                        sections.append(
                            f'<figure class="my-6">\n'
                            f'<video src="{safe_url}" autoplay controls loop muted playsinline class="w-full border-4 border-black"></video>'
                            f"{figcaption}\n</figure>"
                        )
                    else:
                        safe_url = html.escape(media_url, quote=True)
                        sections.append(
                            f'<figure class="my-6">\n'
                            f'<img src="{safe_url}" alt="{safe_alt}" loading="lazy" class="w-full border-4 border-black" />'
                            f"{figcaption}\n</figure>"
                        )
            continue

        rendered = render_article_block_text(block)
        if not rendered:
            continue

        if btype in ("HeaderOne", "HeaderTwo"):
            sections.append(f"## {rendered}")
        elif btype == "HeaderThree":
            sections.append(f"### {rendered}")
        else:
            sections.append(rendered)

    _flush_list()
    return "\n\n".join(sections).strip() + "\n"


def build_article_description(blocks: list[dict], fallback_title: str) -> str:
    paragraphs: list[str] = []
    for block in blocks:
        btype_obj = block.get("type")
        btype = btype_obj.get("name") if isinstance(btype_obj, dict) else str(btype_obj or "")
        if btype != "Paragraph":
            continue
        plain = re.sub(r"\s+", " ", html.unescape(str(block.get("text") or ""))).strip()
        if plain:
            paragraphs.append(plain)
        if len(paragraphs) >= 2:
            break

    if not paragraphs:
        return truncate_on_word_boundary(fallback_title, 160)
    if len(paragraphs[0]) < 60 and len(paragraphs) >= 2:
        combined = f"{paragraphs[0]} — {paragraphs[1]}"
    else:
        combined = paragraphs[0]
    return truncate_on_word_boundary(combined, 160)


def infer_article_tags(title: str, intro_text: str) -> list[str]:
    haystack = f"{title}\n{intro_text}"
    tags: list[str] = []
    for label, pattern in ARTICLE_TOPIC_RULES:
        if pattern.search(haystack) and label not in tags:
            tags.append(label)

    kind_tag = "Guide" if re.search(r"\b(?:guide|how\s+to)\b", title, re.IGNORECASE) else "Article"
    if kind_tag not in tags:
        tags.append(kind_tag)
    return tags or ["Article"]


def parse_articles(
    article_payloads: list[dict],
    article_meta_payloads: list[dict],
    author_handle: str,
    author_name: str,
    article_media_dir: str | None = None,
    force_media: bool = False,
) -> list[dict]:
    if not article_payloads:
        return []

    meta_by_id: dict[str, dict] = {}
    for entry in article_meta_payloads:
        meta = entry.get("articleMetadata", entry) if isinstance(entry, dict) else {}
        if not isinstance(meta, dict):
            continue
        mid = str(meta.get("articleId") or meta.get("id") or "").strip()
        if mid:
            meta_by_id[mid] = meta

    same_length_pair = len(article_payloads) == len(article_meta_payloads)
    results: list[dict] = []
    used_slugs: set[str] = set()

    for idx, entry in enumerate(article_payloads):
        art = entry.get("article", entry) if isinstance(entry, dict) else {}
        if not isinstance(art, dict):
            continue
        article_id = str(art.get("id") or art.get("articleId") or "").strip()
        if not article_id:
            continue

        meta = meta_by_id.get(article_id)
        if meta is None and same_length_pair:
            raw_meta = article_meta_payloads[idx]
            meta = raw_meta.get("articleMetadata", raw_meta) if isinstance(raw_meta, dict) else {}
        meta = meta or {}

        lifecycle_name = (
            ((meta.get("lifecycleState") or {}).get("lifecycle") or {}).get("name")
            if isinstance(meta.get("lifecycleState"), dict)
            else None
        )
        if lifecycle_name and lifecycle_name != "Published":
            continue

        title = re.sub(r"\s+", " ", html.unescape(str(art.get("title") or ""))).strip()
        if not title:
            title = f"Article {article_id}"

        base_slug = slugify_article_title(title, article_id)
        slug = base_slug
        suffix = 2
        while slug in used_slugs:
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        used_slugs.add(slug)

        blocks = ((art.get("content") or {}).get("blocks")) or []
        description = build_article_description(blocks, title)
        markdown_body = render_article_markdown(
            blocks,
            article_media_dir=article_media_dir,
            force_media=force_media,
        )

        pub_ms = safe_int(meta.get("firstPublishedAtMs") or meta.get("createdAtMs"))
        if pub_ms > 0:
            pub_date = datetime.fromtimestamp(pub_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        else:
            pub_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        tweet_id = str(meta.get("tweetId") or "").strip()
        if tweet_id:
            source_url = (
                f"https://x.com/{author_handle}/status/{tweet_id}"
                if author_handle
                else f"https://x.com/i/web/status/{tweet_id}"
            )
        else:
            source_url = f"https://x.com/i/article/{article_id}"

        cover_image = str(art.get("coverMedia") or "").strip() or None
        tags = infer_article_tags(title, description)

        results.append(
            {
                "id": article_id,
                "tweetId": tweet_id,
                "slug": slug,
                "title": title,
                "description": description,
                "pubDate": pub_date,
                "author": author_name,
                "authorHandle": author_handle,
                "sourceUrl": source_url,
                "sourceName": "X",
                "tags": tags,
                "coverImage": cover_image,
                "body": markdown_body,
            }
        )

    return results


def write_article_markdown(article: dict, articles_dir: str, force: bool) -> str:
    filepath = os.path.join(articles_dir, f"{article['slug']}.md")
    if os.path.exists(filepath) and not force:
        return "skipped"

    existing = load_existing_frontmatter(filepath)
    frontmatter: dict = {
        "title": article["title"],
        "description": article["description"],
        "pubDate": article["pubDate"],
        "author": article["author"],
        "authorHandle": article["authorHandle"],
        "sourceUrl": article["sourceUrl"],
        "sourceName": article["sourceName"],
        "tags": article["tags"],
    }
    if article.get("coverImage"):
        frontmatter["coverImage"] = article["coverImage"]
    frontmatter["draft"] = bool(existing.get("draft", False))

    yaml_block = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True)
    content = f"---\n{yaml_block}---\n\n{article['body']}"

    os.makedirs(articles_dir, exist_ok=True)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return "written"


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
    note_entries: list[dict] | None = None,
    articles: list[dict] | None = None,
    link_article_slugs: bool = False,
    articles_dir: str | None = None,
) -> tuple[list[dict], dict]:
    stats = {
        "total_raw": len(raw_entries),
        "excluded_retweets": 0,
        "excluded_replies": 0,
        "missing_id": 0,
        "merged_note_tweets": 0,
        "enriched_article_tweets": 0,
    }
    article_by_id = {a["id"]: a for a in (articles or []) if a.get("id")}
    article_by_tweet_id = {a["tweetId"]: a for a in (articles or []) if a.get("tweetId")}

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

        matched_note = match_note_tweet(dt, raw_text, note_entries or [])
        if matched_note and len(matched_note["text"]) >= len(raw_text):
            excerpt = clean_tweet_text(
                tweet,
                override_text=matched_note["text"],
                extra_urls=matched_note["urls"],
            )
            stats["merged_note_tweets"] += 1
        else:
            excerpt = clean_tweet_text(tweet)

        # Match published X Article via metadata.tweetId or /i/article/<id> URL
        matched_article = article_by_tweet_id.get(tweet_id)
        if matched_article is None:
            for url_ent in (tweet.get("entities") or {}).get("urls") or []:
                expanded = str(url_ent.get("expanded_url") or "")
                m = ARTICLE_URL_RE.search(expanded)
                if m and m.group(1) in article_by_id:
                    matched_article = article_by_id[m.group(1)]
                    break
        if matched_article is None:
            m = ARTICLE_URL_RE.search(excerpt)
            if m and m.group(1) in article_by_id:
                matched_article = article_by_id[m.group(1)]

        title = f"Post by {author_name}"
        article_slug = None
        is_article_tweet = False

        if matched_article is not None:
            is_article_tweet = True
            stats["enriched_article_tweets"] += 1
            title = matched_article["title"]
            cleaned_lines = [
                re.sub(r"[ \t]+", " ", ARTICLE_URL_RE.sub("", line)).strip()
                for line in excerpt.splitlines()
            ]
            excerpt = "\n".join(line for line in cleaned_lines if line).strip()
            if not excerpt:
                excerpt = matched_article["description"]
            if link_article_slugs or (
                articles_dir
                and os.path.exists(os.path.join(articles_dir, f"{matched_article['slug']}.md"))
            ):
                article_slug = matched_article["slug"]

        if not excerpt:
            continue

        single_line = re.sub(r"\s+", " ", excerpt).strip()
        description = truncate_on_word_boundary(single_line, 160)
        source_url = (
            f"https://x.com/{author_handle}/status/{tweet_id}"
            if author_handle
            else f"https://x.com/i/web/status/{tweet_id}"
        )

        posts.append(
            {
                "id": tweet_id,
                "title": title,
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
                "isArticleTweet": is_article_tweet,
                "articleSlug": article_slug,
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
    include_article_tweets: bool = False,
) -> list[dict]:
    filtered = []
    for post in posts:
        if since_date and post["pubDate"] < since_date:
            continue
        if until_date and post["pubDate"] > until_date:
            continue
        force_keep = include_article_tweets and post.get("isArticleTweet")
        if not force_keep:
            if post["likes"] < min_likes:
                continue
            if post["retweets"] < min_retweets:
                continue
        filtered.append(post)

    filtered.sort(key=lambda p: (p["likes"], p["retweets"], p["pubDate"]), reverse=True)
    if top_n is not None and top_n >= 0:
        if include_article_tweets:
            top_slice = filtered[:top_n]
            top_ids = {p["id"] for p in top_slice}
            extra_articles = [p for p in filtered[top_n:] if p.get("isArticleTweet") and p["id"] not in top_ids]
            filtered = top_slice + extra_articles
        else:
            filtered = filtered[:top_n]
    return filtered


def print_inspection(
    author_name: str,
    author_handle: str,
    raw_stats: dict,
    candidate_posts: list[dict],
    articles: list[dict],
    limit: int,
) -> None:
    print(f"Account: {author_name} (@{author_handle or 'unknown'})")
    print(
        f"Tweets: {raw_stats['total_raw']} total | "
        f"{raw_stats['excluded_retweets']} retweets excluded | "
        f"{raw_stats['excluded_replies']} replies excluded | "
        f"{raw_stats.get('merged_note_tweets', 0)} note-tweets merged | "
        f"{raw_stats.get('enriched_article_tweets', 0)} article tweets enriched | "
        f"{len(candidate_posts)} matching posts"
    )
    if articles:
        print(f"Published X Articles detected: {len(articles)}")
        for art in articles:
            print(f"  - {art['pubDate']} | {art['slug']} | {art['title']} ({len(art['description'])} char desc)")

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
    print(f"{'Date':<10} | {'Likes':>5} | {'RTs':>4} | {'Flag':<4} | {'ID':<19} | Excerpt")
    print("-" * 112)
    for post in preview:
        flag = "ART" if post.get("isArticleTweet") else ("MED" if post.get("hasMedia") else "")
        snippet = re.sub(r"\s+", " ", post["excerpt"]).strip()
        if len(snippet) > 65:
            snippet = snippet[:62] + "..."
        print(f"{post['pubDate']:<10} | {post['likes']:>5} | {post['retweets']:>4} | {flag:<4} | {post['id']:<19} | {snippet}")


def write_post_markdown(post: dict, tags: list[str], output_dir: str, force: bool) -> str:
    filepath = os.path.join(output_dir, f"x-post-{post['id']}.md")
    if os.path.exists(filepath) and not force:
        return "skipped"

    existing = load_existing_frontmatter(filepath)
    author = post["author"]
    title = post.get("title") or f"Post by {author}"
    frontmatter: dict = {
        "title": title,
        "description": post["description"] or title,
        "excerpt": post["excerpt"] or post["description"] or title,
        "pubDate": post["pubDate"],
        "author": author,
        "authorHandle": post["authorHandle"],
        "postId": post["id"],
        "sourceUrl": post["sourceUrl"],
        "sourceName": "X",
    }
    if post.get("articleSlug"):
        frontmatter["articleSlug"] = post["articleSlug"]
    frontmatter["likes"] = post["likes"]
    frontmatter["retweets"] = post["retweets"]
    frontmatter["hasMedia"] = bool(post.get("hasMedia", False))
    frontmatter["tags"] = tags
    frontmatter["draft"] = bool(existing.get("draft", False))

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
        description="Inspect or import posts and X Articles from an official X Data Archive (.zip, folder, or tweets.js)."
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
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR, help="Output directory for news markdown files.")
    parser.add_argument("--articles-dir", default=DEFAULT_ARTICLES_DIR, help="Output directory for article markdown files.")
    parser.add_argument("--article-media-dir", default=DEFAULT_ARTICLE_MEDIA_DIR, help="Local cache directory for article videos.")
    parser.add_argument("--import-articles", action="store_true", help="Export published X Articles into --articles-dir.")
    parser.add_argument(
        "--include-article-tweets",
        action="store_true",
        help="Always include original tweets linked to published X Articles even if below --min-likes.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing markdown files.")
    parser.add_argument("--inspect", action="store_true", help="Analyze archive and print summary without writing files.")
    parser.add_argument("--limit", type=int, default=25, help="Rows to show in --inspect preview table.")
    args = parser.parse_args()

    since_date = parse_date_bound(args.since)
    until_date = parse_date_bound(args.until)
    tags = [t.strip() for t in args.tags.split(",") if t.strip()] or ["X", "News"]

    bundle = read_archive_bundle(args.input)
    account_data = bundle["account"]
    detected_handle = str((account_data or {}).get("username") or "").lstrip("@").strip()
    detected_author = str((account_data or {}).get("accountDisplayName") or detected_handle or "Unknown").strip()

    author_handle = (args.handle or detected_handle).lstrip("@").strip()
    author_name = (args.author or detected_author).strip() or author_handle or "Unknown"

    note_entries = parse_note_tweets(bundle["note_tweets"])
    articles = parse_articles(
        article_payloads=bundle["articles"],
        article_meta_payloads=bundle["article_metadata"],
        author_handle=author_handle,
        author_name=author_name,
        article_media_dir=(args.article_media_dir if (args.import_articles and not args.inspect) else None),
        force_media=args.force,
    )

    posts, raw_stats = normalize_tweets(
        raw_entries=bundle["tweets"],
        author_handle=author_handle,
        author_name=author_name,
        include_replies=args.include_replies,
        include_retweets=args.include_retweets,
        note_entries=note_entries,
        articles=articles,
        link_article_slugs=args.import_articles,
        articles_dir=args.articles_dir,
    )
    ranked = filter_and_rank(
        posts=posts,
        min_likes=args.min_likes,
        min_retweets=args.min_retweets,
        since_date=since_date,
        until_date=until_date,
        top_n=args.top,
        include_article_tweets=args.include_article_tweets,
    )

    if args.inspect:
        print_inspection(author_name, author_handle, raw_stats, ranked, articles, args.limit)
        return

    articles_written = 0
    articles_skipped = 0
    if args.import_articles:
        for article in articles:
            result = write_article_markdown(article, args.articles_dir, args.force)
            if result == "written":
                articles_written += 1
            else:
                articles_skipped += 1
        print(
            f"Articles export complete for @{author_handle or 'unknown'}: "
            f"{articles_written} written, {articles_skipped} skipped (of {len(articles)} published articles)."
        )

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
        f"{written} written, {skipped} skipped (of {len(ranked)} matching posts; "
        f"{raw_stats.get('merged_note_tweets', 0)} note-tweets merged, "
        f"{raw_stats.get('enriched_article_tweets', 0)} article tweets enriched)."
    )


if __name__ == "__main__":
    main()
