import { useState } from "react";
import { Link, useLocation } from "react-router";

import type { Track } from "../../api/client";
import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { Icon, type IconName } from "../../components/Icon";
import { RowButton } from "../../components/RowButton";
import { useSession } from "../account/session";
import { artistNames } from "../music/Credit";
import { type Mark, useMarks, useMarkTrack } from "./api";
import { PlaylistPicker } from "./PlaylistPicker";

const WORDS: Record<Mark, { action: string; off: IconName; on: IconName }> = {
  liked: { action: "Like", off: "like", on: "liked" },
  saved: { action: "Save", off: "save", on: "saved" },
  disliked: { action: "Not for me", off: "dislike", on: "dislike" },
};

function useMark(track: Track, mark: Mark) {
  const marks = useMarks().data;
  const change = useMarkTrack(track.id);
  const isOn = marks?.[mark].includes(track.id) ?? false;
  return {
    /** Before that, a click could mean either. */
    isKnown: marks !== undefined,
    isOn,
    hasFailed: change.isError,
    icon: isOn ? WORDS[mark].on : WORDS[mark].off,
    toggle: () => change.mutate({ mark, on: !isOn }),
  };
}

function MarkIconButton({ track, mark }: { track: Track; mark: "liked" | "saved" }) {
  const { isKnown, isOn, icon, toggle, hasFailed } = useMark(track, mark);
  if (!isKnown) return null;
  return (
    <>
      <RowButton
        icon={icon}
        label={`${WORDS[mark].action} ${track.title} by ${artistNames(track)}`}
        aria-pressed={isOn}
        onClick={toggle}
      />
      {hasFailed && (
        <span role="alert" className="self-center text-sm text-ember">
          Not saved. Try again.
        </span>
      )}
    </>
  );
}

/** Nothing is shown to guests: they have nowhere to keep it. */
export const LikeButton = ({ track }: { track: Track }) => <MarkIconButton track={track} mark="liked" />;
export const SaveButton = ({ track }: { track: Track }) => <MarkIconButton track={track} mark="saved" />;

function MarkButton({ track, mark }: { track: Track; mark: Mark }) {
  const { isKnown, isOn, icon, toggle, hasFailed } = useMark(track, mark);
  return (
    <>
      <button
        type="button"
        aria-pressed={isOn}
        disabled={!isKnown}
        onClick={toggle}
        className={`flex items-center gap-2 aria-pressed:border-ember aria-pressed:text-ember ${QUIET_BUTTON}`}
      >
        <Icon name={icon} />
        {WORDS[mark].action}
      </button>
      {hasFailed && (
        <span role="alert" className="self-center text-sm text-ember">
          Not saved. Try again.
        </span>
      )}
    </>
  );
}

/** Every way to keep a track, with words. For pages about one track. */
export function TrackActions({ track }: { track: Track }) {
  const session = useSession();
  const location = useLocation();
  const [isPicking, setIsPicking] = useState(false);
  if (session.status === "restoring") return null;
  if (session.status === "signed-out") {
    return (
      <p className="text-sm text-fg-muted">
        <Link to="/sign-in" state={{ from: location }} className="text-tide underline">
          Sign in
        </Link>{" "}
        to like this track, save it or add it to a playlist.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <div role="group" aria-label="Keep this track" className="flex flex-wrap gap-2">
        <MarkButton track={track} mark="liked" />
        <MarkButton track={track} mark="saved" />
        <button
          type="button"
          aria-expanded={isPicking}
          onClick={() => setIsPicking(!isPicking)}
          className={`flex items-center gap-2 ${QUIET_BUTTON}`}
        >
          <Icon name="playlist" />
          Add to a playlist
        </button>
        <MarkButton track={track} mark="disliked" />
      </div>
      {isPicking && <PlaylistPicker track={track} />}
    </div>
  );
}
