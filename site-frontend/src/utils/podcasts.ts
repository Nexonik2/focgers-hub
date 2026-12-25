import type { CollectionEntry } from 'astro:content';

export interface PodcastChapter {
  title: string;
  timestamp: number;
  label: string;
}

const CHAPTER_LINE_REGEX =
  /^\s*\(?(\d{1,2}:\d{2}(?::\d{2})?)\)?(?:[\s\u00a0]*[-–—:][\s\u00a0]*|[\s\u00a0]+)(.+)$/;

const INLINE_TIMESTAMP_REGEX = /\((\d{1,2}:\d{2}(?::\d{2})?)\)/g;
const URL_REGEX = /(https?:\/\/[^\s<>"']+)/g;

const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
};

export function decodeHtmlEntities(text: string): string {
  return text.replace(/&(#x?[0-9a-fA-F]+|[a-zA-Z]+);/g, (match, entity: string) => {
    if (entity.startsWith('#x') || entity.startsWith('#X')) {
      const code = Number.parseInt(entity.slice(2), 16);
      return Number.isFinite(code) ? String.fromCodePoint(code) : match;
    }
    if (entity.startsWith('#')) {
      const code = Number.parseInt(entity.slice(1), 10);
      return Number.isFinite(code) ? String.fromCodePoint(code) : match;
    }
    return NAMED_ENTITIES[entity] ?? match;
  });
}

export function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function parseTimeToSeconds(timeStr: string): number {
  const parts = timeStr.split(':').map(Number);
  if (parts.some((n) => !Number.isFinite(n))) return 0;
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return 0;
}

export function extractChapters(summary: string): PodcastChapter[] {
  const decoded = decodeHtmlEntities(summary);
  const chapters: PodcastChapter[] = [];
  const seen = new Set<number>();

  for (const rawLine of decoded.split(/\r?\n/)) {
    const match = rawLine.match(CHAPTER_LINE_REGEX);
    if (!match) continue;
    const label = match[1].trim();
    const title = match[2].replace(/\u00a0/g, ' ').trim();
    const timestamp = parseTimeToSeconds(label);
    if (!title || seen.has(timestamp)) continue;
    seen.add(timestamp);
    chapters.push({ title, timestamp, label });
  }

  return chapters;
}

export function resolveChapters(podcast: CollectionEntry<'podcasts'>): PodcastChapter[] {
  if (Array.isArray(podcast.data.chapters) && podcast.data.chapters.length > 0) {
    return podcast.data.chapters;
  }
  return extractChapters(podcast.data.summary);
}

export function getChronologicalEpisodeNumber(
  podcast: CollectionEntry<'podcasts'>,
  sortedNewestFirst: CollectionEntry<'podcasts'>[]
): number {
  if (podcast.data.episodeNumber > 0) {
    return podcast.data.episodeNumber;
  }
  const index = sortedNewestFirst.findIndex((item) => item.id === podcast.id);
  return index >= 0 ? sortedNewestFirst.length - index : sortedNewestFirst.length;
}

export function getPlainSummary(summary: string, maxLength?: number): string {
  const clean = decodeHtmlEntities(summary)
    .replace(/\u00a0/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!maxLength || clean.length <= maxLength) return clean;
  return `${clean.slice(0, maxLength - 1).trimEnd()}…`;
}

function buildTimestampButton(
  label: string,
  episode: { id: string; title: string; audioUrl: string }
): string {
  const seconds = parseTimeToSeconds(label);
  return `<button type="button" class="timestamp-btn bg-focgers-blue text-white px-2 py-0.5 mr-1 border-2 border-black font-pixel text-sm active:translate-y-0.5 transition-transform cursor-pointer align-baseline" data-seek-time="${seconds}" data-episode-id="${escapeHtml(episode.id)}" data-audio-url="${escapeHtml(episode.audioUrl)}" data-title="${escapeHtml(episode.title)}">[${escapeHtml(label)}]</button>`;
}

function linkifyEscapedText(escapedText: string): string {
  return escapedText.replace(URL_REGEX, (rawUrl) => {
    let url = rawUrl;
    let trailing = '';
    while (/[.,;:!?)]$/.test(url)) {
      trailing = url.slice(-1) + trailing;
      url = url.slice(0, -1);
    }
    return `<a href="${url}" target="_blank" rel="noopener noreferrer" class="text-focgers-blue font-bold underline hover:text-black break-all">${url}</a>${trailing}`;
  });
}

export function formatShowNotesHtml(
  summary: string,
  episode: { id: string; title: string; audioUrl: string },
  options?: { collapseBlankLines?: boolean }
): string {
  const decoded = decodeHtmlEntities(summary).replace(/\u00a0/g, ' ');
  const lines = options?.collapseBlankLines
    ? decoded.split(/\r?\n/).filter((line) => line.trim().length > 0)
    : decoded.split(/\r?\n/);

  return lines
    .map((line) => {
      const chapterMatch = line.match(CHAPTER_LINE_REGEX);
      if (chapterMatch) {
        const label = chapterMatch[1].trim();
        const rest = chapterMatch[2].trim();
        const linkedRest = linkifyEscapedText(escapeHtml(rest));
        return `${buildTimestampButton(label, episode)}${linkedRest}`;
      }

      const escapedLine = escapeHtml(line);
      const withInlineTimestamps = escapedLine.replace(
        INLINE_TIMESTAMP_REGEX,
        (_match, timeStr: string) => buildTimestampButton(timeStr, episode)
      );
      return linkifyEscapedText(withInlineTimestamps);
    })
    .join('<br />');
}
