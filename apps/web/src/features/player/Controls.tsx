import { useEffect, useState } from "react";

import { Icon } from "../../components/Icon";
import { formatDuration } from "../songs/format";
import { usePlayer } from "./context";

const round = "grid size-11 shrink-0 place-items-center rounded-full transition-colors";

export function TransportButtons() {
  const { phase, index, queue, toggle, next, previous } = usePlayer();
  const isPlaying = phase === "playing" || phase === "loading";
  return (
    <div className="flex items-center gap-1">
      <button type="button" onClick={previous} aria-label="Previous track" className={`${round} hidden hover:bg-surface sm:grid`}>
        <Icon name="previous" />
      </button>
      <button
        type="button"
        onClick={toggle}
        aria-label={isPlaying ? "Pause" : "Play"}
        aria-busy={phase === "loading"}
        className={`${round} bg-ember text-ink hover:opacity-90 ${phase === "loading" ? "animate-pulse" : ""}`}
      >
        <Icon name={isPlaying ? "pause" : "play"} />
      </button>
      <button
        type="button"
        onClick={next}
        disabled={index + 1 >= queue.length}
        aria-label="Next track"
        className={`${round} hover:bg-surface disabled:opacity-40`}
      >
        <Icon name="next" />
      </button>
    </div>
  );
}

export function SeekBar({ className = "" }: { className?: string }) {
  const { audio, current } = usePlayer();
  const [time, setTime] = useState(audio.currentTime);
  const [streamLength, setStreamLength] = useState(audio.duration);

  useEffect(() => {
    const update = () => {
      setTime(audio.currentTime);
      setStreamLength(audio.duration);
    };
    const events = ["timeupdate", "seeking", "durationchange", "emptied"] as const;
    for (const name of events) audio.addEventListener(name, update);
    return () => {
      for (const name of events) audio.removeEventListener(name, update);
    };
  }, [audio]);

  const canSeek = Number.isFinite(streamLength);
  const length = canSeek ? streamLength : (current?.track.duration_ms ?? 0) / 1000;
  const [elapsed, total] = [formatDuration(time * 1000), formatDuration(length * 1000)];
  return (
    <div className={`flex items-center gap-3 font-mono text-xs text-fg-muted ${className}`}>
      <span aria-hidden="true">{elapsed}</span>
      <input
        type="range"
        aria-label="Position"
        aria-valuetext={`${elapsed} of ${total}`}
        min={0}
        max={Math.max(1, Math.floor(length))}
        step={1}
        value={Math.min(time, length)}
        disabled={!canSeek}
        onChange={(event) => {
          // Update at once. Otherwise React puts the old value back before the browser's `change`
          // event, which then seeks back to it.
          const target = Number(event.target.value);
          setTime(target);
          audio.currentTime = target;
        }}
        className="h-6 min-w-0 flex-1 cursor-pointer accent-ember disabled:cursor-default"
      />
      <span aria-hidden="true">{total}</span>
    </div>
  );
}

export function VolumeControl() {
  const { audio } = usePlayer();
  const [volume, setVolume] = useState(audio.volume);
  const [isMuted, setIsMuted] = useState(audio.muted);

  useEffect(() => {
    const update = () => {
      setVolume(audio.volume);
      setIsMuted(audio.muted);
    };
    audio.addEventListener("volumechange", update);
    return () => audio.removeEventListener("volumechange", update);
  }, [audio]);

  return (
    <div className="flex items-center">
      <button
        type="button"
        onClick={() => {
          audio.muted = !audio.muted;
        }}
        aria-label={isMuted ? "Unmute" : "Mute"}
        className={`${round} hover:bg-surface`}
      >
        <Icon name={isMuted ? "muted" : "volume"} />
      </button>
      <input
        type="range"
        aria-label="Volume"
        aria-valuetext={`${Math.round(volume * 100)}%`}
        min={0}
        max={1}
        step={0.05}
        value={volume}
        onChange={(event) => {
          const target = Number(event.target.value);
          setVolume(target); // At once, as in SeekBar.
          audio.volume = target;
          audio.muted = false;
        }}
        className="h-6 w-24 cursor-pointer accent-ember"
      />
    </div>
  );
}
