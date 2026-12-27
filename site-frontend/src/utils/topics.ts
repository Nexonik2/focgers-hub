import type { CollectionEntry } from 'astro:content';

export interface TopicTag {
  label: string;
  slug: string;
}

export interface TopicBucket {
  label: string;
  slug: string;
  podcasts: CollectionEntry<'podcasts'>[];
  news: CollectionEntry<'news'>[];
  articles: CollectionEntry<'articles'>[];
  totalCount: number;
}

interface CanonicalTopicRule {
  label: string;
  pattern: RegExp;
}

const CANONICAL_TOPICS: CanonicalTopicRule[] = [
  { label: 'Starknet', pattern: /starknet|starkware/i },
  { label: 'Dojo', pattern: /\bdojo\b|ohayo_dojo/i },
  { label: 'Cambria', pattern: /\bcambria\b|playcambria/i },
  { label: 'Realms & Eternum', pattern: /\brealms\b|\beternum\b|realms_gg|lootrealms/i },
  { label: 'Loot Survivor', pattern: /loot\s*survivor|lootsurvivor/i },
  { label: 'Gigaverse', pattern: /gigaverse|playgigaverse/i },
  { label: 'The Beacon', pattern: /\bthe\s+beacon\b|the_beacon_gg/i },
  { label: 'Citadel', pattern: /0xcitadel/i },
  { label: 'Proof of Play', pattern: /proof\s+of\s+play|pirate\s+nation/i },
  { label: 'Sui', pattern: /\bsui\b/i },
  { label: 'Dark Forest', pattern: /dark\s+forest/i },
  { label: 'Kamigotchi', pattern: /kamigotchi/i },
  { label: 'Jokers of Neon', pattern: /jokers\s+of\s+neon|jokers_of_neon/i },
  { label: 'POW!', pattern: /\bpow!|\bpow\b|pow_sn|\bart\s*\/?\s*peace\b/i },
  { label: 'Ponziland', pattern: /ponziland|ponzidotland/i },
  {
    label: 'Game Economy',
    pattern: /game\s+econom(?:y|ies)|mmo\s+econom(?:y|ies)|onchain\s+econom(?:y|ies)|tokenomics/i,
  },
  { label: 'AI Agents', pattern: /\bai\s+agents?\b/i },
];

const GENERIC_META_TAGS = new Set(['x', 'news', 'curated', 'podcast', 'article', 'guide']);

export function slugifyTopic(tag: string): string {
  return tag
    .trim()
    .toLowerCase()
    .replace(/&/g, ' ')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

export function extractEcosystemTags(text: string, explicitTags: string[] = []): string[] {
  const result: string[] = [];
  const seenSlugs = new Set<string>();

  const filteredExplicit = explicitTags
    .map((tag) => tag.trim())
    .filter((tag) => tag.length > 0 && !GENERIC_META_TAGS.has(tag.toLowerCase()));

  const addTag = (label: string): void => {
    const slug = slugifyTopic(label);
    if (!slug || seenSlugs.has(slug)) return;
    seenSlugs.add(slug);
    result.push(label);
  };

  for (const rule of CANONICAL_TOPICS) {
    const matchesText = rule.pattern.test(text);
    const matchesExplicit = filteredExplicit.some((tag) => rule.pattern.test(tag));
    if (matchesText || matchesExplicit) {
      addTag(rule.label);
    }
  }

  for (const tag of filteredExplicit) {
    const matchesCanonical = CANONICAL_TOPICS.some((rule) => rule.pattern.test(tag));
    if (!matchesCanonical) {
      addTag(tag);
    }
  }

  return result;
}

export function extractTopicTags(text: string, explicitTags: string[] = []): TopicTag[] {
  return extractEcosystemTags(text, explicitTags).map((label) => ({
    label,
    slug: slugifyTopic(label),
  }));
}

export function getAllTopicBuckets(
  podcasts: CollectionEntry<'podcasts'>[],
  news: CollectionEntry<'news'>[],
  articles: CollectionEntry<'articles'>[]
): TopicBucket[] {
  const buckets = new Map<string, TopicBucket>();

  const getOrCreateBucket = (label: string): TopicBucket | null => {
    const slug = slugifyTopic(label);
    if (!slug) return null;
    let bucket = buckets.get(slug);
    if (!bucket) {
      bucket = {
        label,
        slug,
        podcasts: [],
        news: [],
        articles: [],
        totalCount: 0,
      };
      buckets.set(slug, bucket);
    }
    return bucket;
  };

  for (const podcast of podcasts) {
    const tags = extractEcosystemTags(`${podcast.data.title}\n${podcast.data.summary}`);
    for (const label of tags) {
      getOrCreateBucket(label)?.podcasts.push(podcast);
    }
  }

  for (const item of news) {
    if (item.data.draft) continue;
    const tags = extractEcosystemTags(
      `${item.data.title}\n${item.data.excerpt || item.data.description}`,
      item.data.tags
    );
    for (const label of tags) {
      getOrCreateBucket(label)?.news.push(item);
    }
  }

  for (const article of articles) {
    if (article.data.draft) continue;
    const tags = extractEcosystemTags(
      `${article.data.title}\n${article.data.description}`,
      article.data.tags
    );
    for (const label of tags) {
      getOrCreateBucket(label)?.articles.push(article);
    }
  }

  const result: TopicBucket[] = [];

  for (const bucket of buckets.values()) {
    bucket.podcasts.sort(
      (a, b) =>
        b.data.pubDate.valueOf() - a.data.pubDate.valueOf() ||
        b.data.episodeNumber - a.data.episodeNumber
    );
    bucket.news.sort(
      (a, b) =>
        b.data.pubDate.valueOf() - a.data.pubDate.valueOf() ||
        (b.data.postId || b.id).localeCompare(a.data.postId || a.id)
    );
    bucket.articles.sort((a, b) => b.data.pubDate.valueOf() - a.data.pubDate.valueOf());

    bucket.totalCount = bucket.podcasts.length + bucket.news.length + bucket.articles.length;
    if (bucket.totalCount > 0) {
      result.push(bucket);
    }
  }

  result.sort((a, b) => b.totalCount - a.totalCount || a.label.localeCompare(b.label));
  return result;
}
