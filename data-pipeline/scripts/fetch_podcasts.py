import os
import requests
import feedparser
import yaml
import re
from datetime import datetime
from email.utils import parsedate_to_datetime

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "../../site-frontend"))
CONTENT_DIR = os.path.join(FRONTEND_DIR, "src/content/podcasts")
IMAGE_DIR = os.path.join(FRONTEND_DIR, "public/images/podcasts")

# Ensure directories exist
os.makedirs(CONTENT_DIR, exist_ok=True)
os.makedirs(IMAGE_DIR, exist_ok=True)

APPLE_PODCAST_ID = "1835304082"

def fetch_podcasts():
    print("Locating Focgers Podcast via iTunes API...")
    itunes_api = f"https://itunes.apple.com/lookup?id={APPLE_PODCAST_ID}"
    response = requests.get(itunes_api).json()

    if response['resultCount'] == 0:
        print("Podcast not found.")
        return

    feed_url = response['results'][0]['feedUrl']
    
    print("Parsing RSS Feed...")
    feed = feedparser.parse(feed_url)

    for entry in feed.entries:
        title = entry.get('title', 'Unknown Title')
        
        # Parse Publish Date
        if 'published' in entry:
            dt = parsedate_to_datetime(entry.published)
            pubDate = dt.strftime('%Y-%m-%d')
        else:
            pubDate = datetime.today().strftime('%Y-%m-%d')

        # Extract audio link
        audioUrl = ''
        for link in entry.get('links', []):
            if link.get('type') == 'audio/mpeg':
                audioUrl = link.get('href')
                break

        episodeNumber = entry.get('itunes_episode', 0)
        duration = entry.get('itunes_duration', '00:00:00')
        raw_summary = entry.get('summary', 'No summary available.')
        # Strip all HTML tags using regex
        summary = re.sub('<[^<]+>', '', raw_summary)
        
        # Download Image (Anti-Hotlinking)
        image_url = entry.get('image', {}).get('href') or feed.feed.image.href
        local_image_path = ""
        
        if image_url:
            image_filename = f"podcast_cover.jpg" # Keeping it simple for the main show cover
            image_filepath = os.path.join(IMAGE_DIR, image_filename)
            if not os.path.exists(image_filepath):
                try:
                    img_data = requests.get(image_url).content
                    with open(image_filepath, 'wb') as handler:
                        handler.write(img_data)
                except Exception as e:
                    print(f"Failed to download image: {e}")
            local_image_path = f"/images/podcasts/{image_filename}"

        # strict Schema formatting
        frontmatter = {
            'title': title,
            'episodeNumber': int(episodeNumber) if episodeNumber else 0,
            'pubDate': pubDate,
            'audioUrl': audioUrl,
            'duration': duration,
            'spotifyUrl': '', 
            'youtubeUrl': '', 
            'summary': summary,
            'coverImage': local_image_path
        }

        # Save to markdown
        safe_title = "".join([c for c in title if c.isalpha() or c.isdigit() or c==' ']).rstrip().replace(" ", "-").lower()
        md_filename = os.path.join(CONTENT_DIR, f"{safe_title}.md")

        with open(md_filename, 'w', encoding='utf-8') as f:
            f.write("---\n")
            yaml.dump(frontmatter, f, default_flow_style=False, allow_unicode=True)
            f.write("---\n\n")
            f.write(summary)

    print(f"Pipeline Execution Complete. Downloaded {len(feed.entries)} episodes.")

if __name__ == "__main__":
    fetch_podcasts()