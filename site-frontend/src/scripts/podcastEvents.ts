import type { FocgersPlayerState, PlayPodcastDetail } from '../env';

export type { PlayPodcastDetail };

interface EpisodeProgressEntry {
  currentTime: number;
  duration: number;
  updatedAt: number;
}

const PROGRESS_STORAGE_KEY = 'focgers_episode_progress';
const copyResetTimers = new WeakMap<HTMLElement, number>();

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

function readSavedProgressMap(): Record<string, EpisodeProgressEntry> {
  try {
    const raw = localStorage.getItem(PROGRESS_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function formatProgressTime(time: number): string {
  if (!Number.isFinite(time) || time < 0) return '0:00';
  const total = Math.floor(time);
  const hrs = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hrs > 0) {
    return `${hrs}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  }
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

function syncPodcastCardsUi(stateOverride?: FocgersPlayerState | null): void {
  const state = stateOverride !== undefined ? stateOverride : (window.__FOCGERS_PLAYER_STATE ?? null);
  const progressMap = readSavedProgressMap();
  const containers = document.querySelectorAll(
    '[data-episode-card], [data-podcast-card][data-episode-id], [data-podcast-detail]'
  );

  containers.forEach((container) => {
    const el = container as HTMLElement;
    const epId = el.dataset.episodeId;
    if (!epId) return;

    const isCurrent = Boolean(state?.episodeId && state.episodeId === epId);
    const isPlaying = isCurrent && !state?.paused;

    if (el.matches('[data-episode-card], [data-podcast-card][data-episode-id]')) {
      el.classList.toggle('episode-card-playing', isPlaying);
    }

    el.querySelectorAll('[data-now-playing-badge]').forEach((badge) => {
      badge.classList.toggle('hidden', !isPlaying);
    });

    el.querySelectorAll('[data-play-podcast]').forEach((btn) => {
      const playBtn = btn as HTMLButtonElement;
      if (playBtn.dataset.episodeId && playBtn.dataset.episodeId !== epId) return;

      playBtn.setAttribute('aria-pressed', String(isPlaying));
      const labelEl = playBtn.querySelector('[data-play-label]') as HTMLElement | null;
      if (labelEl) {
        const playText = labelEl.dataset.labelPlay || '▶';
        const pauseText = labelEl.dataset.labelPause || '❚❚';
        labelEl.textContent = isPlaying ? pauseText : playText;
      }
    });

    el.querySelectorAll('[data-progress-wrapper]').forEach((wrapperEl) => {
      const wrapper = wrapperEl as HTMLElement;
      const saved = progressMap[epId];
      const prog =
        isCurrent && state && Number.isFinite(state.duration) && state.duration > 0
          ? { currentTime: state.currentTime, duration: state.duration }
          : saved;

      const showProgress = Boolean(
        prog &&
          Number.isFinite(prog.duration) &&
          prog.duration > 0 &&
          Number.isFinite(prog.currentTime) &&
          prog.currentTime >= 1
      );

      wrapper.classList.toggle('hidden', !showProgress);
      if (!showProgress || !prog) return;

      const pct = Math.min(100, Math.max(0, Math.round((prog.currentTime / prog.duration) * 100)));
      const labelEl = wrapper.querySelector('[data-progress-label]');
      const pctEl = wrapper.querySelector('[data-progress-pct]');
      const barEl = wrapper.querySelector('[data-progress-bar]') as HTMLElement | null;

      if (labelEl) {
        labelEl.textContent = `${formatProgressTime(prog.currentTime)} / ${formatProgressTime(prog.duration)}`;
      }
      if (pctEl) {
        pctEl.textContent = `${pct}%`;
      }
      if (barEl) {
        barEl.style.width = `${pct}%`;
      }
    });
  });
}

async function copyTextToClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall back to execCommand below
    }
  }

  try {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.left = '-9999px';
    document.body.appendChild(textarea);
    textarea.select();
    const legacyDoc = document as unknown as { execCommand?: (commandId: string) => boolean };
    const ok = typeof legacyDoc.execCommand === 'function' ? legacyDoc.execCommand('copy') : false;
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

function handleCopyFeedback(copyBtn: HTMLElement): void {
  const labelEl = (copyBtn.querySelector('[data-copy-label]') as HTMLElement | null) || copyBtn;
  if (copyBtn.dataset.originalLabel === undefined) {
    copyBtn.dataset.originalLabel = labelEl.textContent ?? '';
  }

  const prevTimer = copyResetTimers.get(copyBtn);
  if (prevTimer !== undefined) {
    window.clearTimeout(prevTimer);
  }

  labelEl.textContent = 'COPIED!';
  const timerId = window.setTimeout(() => {
    labelEl.textContent = copyBtn.dataset.originalLabel ?? '';
    copyResetTimers.delete(copyBtn);
  }, 1800);
  copyResetTimers.set(copyBtn, timerId);
}

function dispatchPlayPodcast(detail: PlayPodcastDetail): void {
  document.dispatchEvent(new CustomEvent<PlayPodcastDetail>('play-podcast', { detail }));
}

function bootstrapDeepLinkFromUrl(): void {
  const detailEl = document.querySelector('[data-podcast-detail]') as HTMLElement | null;
  if (!detailEl) return;

  const rawT = new URLSearchParams(window.location.search).get('t');
  if (rawT === null || rawT.trim() === '') return;

  const t = Number(rawT);
  if (!Number.isFinite(t) || t < 0) return;

  const episodeId = detailEl.dataset.episodeId;
  const audioUrl = detailEl.dataset.audioUrl;
  const title = detailEl.dataset.title;
  if (!episodeId || !audioUrl || !title) return;

  dispatchPlayPodcast({
    audioUrl,
    title,
    episodeId,
    chapters: readChaptersFromContainer(detailEl),
    seekTime: t,
  });
}

export function initPodcastEvents(): void {
  if (window.FOCGERS_PODCAST_EVENTS_BOUND) return;
  window.FOCGERS_PODCAST_EVENTS_BOUND = true;

  document.addEventListener('focgers-player-state', (event) => {
    const detail = (event as CustomEvent<FocgersPlayerState>).detail;
    syncPodcastCardsUi(detail);
  });

  document.addEventListener('astro:page-load', () => {
    syncPodcastCardsUi();
    bootstrapDeepLinkFromUrl();
  });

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

    const copyBtn = target.closest('[data-copy-link]') as HTMLElement | null;
    if (copyBtn) {
      const rawUrl = copyBtn.dataset.copyLink;
      if (!rawUrl) return;
      const absoluteUrl = new URL(rawUrl, window.location.origin).toString();
      void copyTextToClipboard(absoluteUrl).then((copied) => {
        if (copied) {
          handleCopyFeedback(copyBtn);
        }
      });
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

      const toggleIfActive = playBtn.dataset.toggleIfActive === 'true';
      dispatchPlayPodcast({
        audioUrl,
        title,
        episodeId,
        chapters: readChaptersFromContainer(playBtn),
        ...(toggleIfActive ? { toggleIfActive: true } : {}),
      });
    }
  });

  syncPodcastCardsUi();
}

initPodcastEvents();
