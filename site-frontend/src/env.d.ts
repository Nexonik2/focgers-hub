/// <reference types="astro/client" />

export interface FocgersPlayerState {
  episodeId: string | null;
  paused: boolean;
  currentTime: number;
  duration: number;
}

export interface PlayPodcastDetail {
  audioUrl: string;
  title: string;
  episodeId: string;
  chapters: { title: string; timestamp: number; label?: string }[];
  seekTime?: number;
  toggleIfActive?: boolean;
}

declare global {
  interface Window {
    twttr?: {
      widgets?: {
        load: (el?: Element) => void;
      };
    };
    FOCGERS_PLAYER_INIT?: boolean;
    FOCGERS_PODCAST_EVENTS_BOUND?: boolean;
    __FOCGERS_PLAYER_STATE?: FocgersPlayerState;
  }
}

export {};
