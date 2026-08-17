import os
import requests
import yaml
from datetime import datetime
import re
import html

# Configuration
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, "../../"))
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "site-frontend", "src", "content", "news")
OEMBED_API = "https://publish.twitter.com/oembed"

# List of X (Twitter) posts you want to turn into Focgpedia News items
TARGET_POSTS = [
    "https://x.com/Nexonik/status/2064250816794329260?s=20", 
    "https://x.com/FOCGERS/status/2064317334282813913?s=20",
    "https://x.com/FOCGERS/status/2063994497990549872?s=20"
]

def fetch_x_embed(url):
    """Fetches oEmbed payload."""
    try:
        response = requests.get(OEMBED_API, params={"url": url, "omit_script": "true"})
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"Error fetching oEmbed for {url}: {e}")
        return None

def extract_true_date(post_url, raw_html):
    """
    Uses Twitter's Syndication API to cleanly extract exact timestamps.
    Falls back to HTML parsing if blocked.
    """
    pub_date = datetime.today().strftime('%Y-%m-%d')
    post_id = post_url.split('/')[-1].split('?')[0]
    
    # 1. Fetch metadata via Twitter's widget backend
    syndication_url = f"https://cdn.syndication.twimg.com/tweet-result?id={post_id}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
    
    try:
        res = requests.get(syndication_url, headers=headers, timeout=10)
        if res.status_code == 200:
            data = res.json()
            created_at = data.get("created_at", "")
            if created_at:
                return created_at.split('T')[0]
    except Exception:
        pass 

    # 2. Fallback to HTML regex for date if the API fails
    date_matches = re.findall(r'<a[^>]*>([^<]+)</a>', raw_html)
    if date_matches:
        raw_date_str = date_matches[-1].strip()
        try:
            parsed_date = datetime.strptime(raw_date_str, "%B %d, %Y")
            pub_date = parsed_date.strftime("%Y-%m-%d")
        except ValueError:
            pass 
            
    return pub_date

def create_markdown_file(post_url, data):
    post_id = post_url.split('/')[-1].split('?')[0]
    filename = f"x-post-{post_id}.md"
    filepath = os.path.join(OUTPUT_DIR, filename)

    raw_html = data.get("html", "")
    
    # Clean tags and unescape text codes like &mdash; natively for the description
    text_snippet = re.sub('<[^<]+>', '', raw_html).strip()
    clean_text = re.sub(r'pic\.twitter\.com/\w+', '', text_snippet).strip()
    clean_text = html.unescape(clean_text)
    
    description = clean_text[:157] + "..." if len(clean_text) > 160 else clean_text
    real_date = extract_true_date(post_url, raw_html)

    # Remove dead pic.twitter.com links from the injected HTML body
    clean_html_body = re.sub(r'<a href="https://t\.co/.*?">pic\.twitter\.com/.*?</a>', '', raw_html)

    frontmatter = {
        "title": f"Post by {data.get('author_name', 'X User')}",
        "description": description.replace('"', '\\"'), 
        "pubDate": real_date,
        "author": data.get("author_name", "Unknown"),
        "tags": ["X", "News"],
        "draft": False
    }

    markdown_content = f"---\n{yaml.dump(frontmatter, sort_keys=False)}---\n\n"
    markdown_content += '<div class="whitespace-pre-wrap text-sm md:text-base font-sans">\n'
    markdown_content += clean_html_body
    markdown_content += '\n</div>\n'

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(markdown_content)
    print(f"Successfully compiled news feed item: {filename}")

if __name__ == "__main__":
    for url in TARGET_POSTS:
        embed_data = fetch_x_embed(url)
        if embed_data:
            create_markdown_file(url, embed_data)