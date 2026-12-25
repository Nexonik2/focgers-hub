export interface PlayPodcastDetail {
  audioUrl: string;
  title: string;
  episodeId: string;
  chapters: { title: string; timestamp: number; label?: string }[];
  seekTime?: number;
}

function readChaptersFromContainer(element: Element): PlayPodcastDetail['chapters'] {
  const container = element.closest('[data-podcast-card], [data-podcast-detail]');
  if (!container) return [];
  const jsonScript = container.querySelector('script.podcast-chapters-json');
  if (!jsonScript?.textContent) return [];
  try {
    const parsed = JSON.parse(jsonScript.textContent);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function dispatchPlayPodcast(detail: PlayPodcastDetail): void {
  document.dispatchEvent(new CustomEvent<PlayPodcastDetail>('play-podcast', { detail }));
}

export function initPodcastEvents(): void {
  if (window.FOCGERS_PODCAST_EVENTS_BOUND) return;
  window.FOCGERS_PODCAST_EVENTS_BOUND = true;

  document.addEventListener('click', (event) => {
    const target = event.target as Element | null;
    if (!target) return;

    const showMoreBtn = target.closest('.show-more-toggle') as HTMLButtonElement | null;
    if (showMoreBtn) {
      const container = showMoreBtn.closest('[data-podcast-card], [data-podcast-detail]');
      const summaryContent = container?.querySelector('.summary-content');
      if (summaryContent) {
        const isClamped = summaryContent.classList.toggle('line-clamp-4');
        showMoreBtn.textContent = isClamped ? '+ Show More' : '- Show Less';
        showMoreBtn.setAttribute('aria-expanded', String(!isClamped));
      }
      return;
    }

    const timestampBtn = target.closest('.timestamp-btn') as HTMLButtonElement | null;
    if (timestampBtn) {
      const audioUrl = timestampBtn.dataset.audioUrl;
      const title = timestampBtn.dataset.title;
      const episodeId = timestampBtn.dataset.episodeId;
      const rawSeek = timestampBtn.dataset.seekTime;
      if (!audioUrl || !title || !episodeId) return;

      const seekTime = rawSeek !== undefined ? Number(rawSeek) : undefined;
      dispatchPlayPodcast({
        audioUrl,
        title,
        episodeId,
        chapters: readChaptersFromContainer(timestampBtn),
        ...(seekTime !== undefined && Number.isFinite(seekTime) ? { seekTime } : {}),
      });
      return;
    }

    const playBtn = target.closest('[data-play-podcast]') as HTMLButtonElement | null;
    if (playBtn) {
      const audioUrl = playBtn.dataset.audioUrl;
      const title = playBtn.dataset.title;
      const episodeId = playBtn.dataset.episodeId;
      if (!audioUrl || !title || !episodeId) return;

      dispatchPlayPodcast({
        audioUrl,
        title,
        episodeId,
        chapters: readChaptersFromContainer(playBtn),
      });
    }
  });
}

initPodcastEvents();
