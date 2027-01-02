/** YouTube's embedded player and the script that reports what it does (ADR-012, ADR-013). */

/** The part of https://developers.google.com/youtube/iframe_api_reference that we use. */
export interface YouTubeApi {
  Player: new (
    frame: HTMLIFrameElement,
    options: {
      events: {
        onReady: () => void;
        onStateChange: (event: { data: number }) => void;
        onError: (event: { data: number }) => void;
        onAutoplayBlocked: () => void;
      };
    },
  ) => { loadVideoById: (videoId: string) => void; destroy: () => void };
}

declare global {
  interface Window {
    YT?: Partial<YouTubeApi>;
    onYouTubeIframeAPIReady?: () => void;
  }
}

export const ENDED = 0;
export const PLAYING = 1;
/** YouTube cannot see which site embeds it. Then no video plays, so trying others is useless. */
export const NO_REFERRER = 153;

const SCRIPT_URL = "https://www.youtube.com/iframe_api";

export function embedUrl(videoId: string, { isScripted = false } = {}): string {
  const params = new URLSearchParams({ autoplay: "1", playsinline: "1", rel: "0" });
  if (isScripted) {
    params.set("enablejsapi", "1");
    params.set("origin", window.location.origin);
  }
  return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?${params}`;
}

let loading: Promise<YouTubeApi> | null = null;

/** Loads YouTube's script once. Call it only after the listener pressed Play. */
export function loadYouTubeApi(): Promise<YouTubeApi> {
  const existing = window.YT;
  if (existing?.Player) return Promise.resolve(existing as YouTubeApi);
  loading ??= new Promise<YouTubeApi>((resolve, reject) => {
    const script = document.createElement("script");
    window.onYouTubeIframeAPIReady = () => resolve(window.YT as YouTubeApi);
    script.onerror = () => {
      script.remove();
      loading = null; // The next song tries again.
      reject(new Error("YouTube's script did not load"));
    };
    script.src = SCRIPT_URL;
    document.head.append(script);
  });
  return loading;
}
