/// <reference types="astro/client" />

declare global {
  interface Window {
    twttr?: {
      widgets?: {
        load: (el?: Element) => void;
      };
    };
    FOCGERS_PLAYER_INIT?: boolean;
    FOCGERS_PODCAST_EVENTS_BOUND?: boolean;
  }
}

export {};
