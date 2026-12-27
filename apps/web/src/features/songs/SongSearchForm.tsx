import { type FormEvent, useId, useState } from "react";
import { useNavigate } from "react-router";

import { Icon } from "../../components/Icon";

const MAX_QUERY_LENGTH = 120; // API_SPECIFICATION.md section 5.12

/** Searches on submit, not per key press: a live MusicBrainz search can take several seconds. */
export function SongSearchForm({
  initialQuery = "",
  action = "/discover",
  name = "Songs",
  label = "Song title, artist or both",
  placeholder = "Tum Hi Ho Arijit Singh",
}: {
  initialQuery?: string;
  /** Page that shows the results; it reads the search from `?q=`. */
  action?: string;
  name?: string;
  label?: string;
  placeholder?: string;
}) {
  const [text, setText] = useState(initialQuery);
  const [isInvalid, setIsInvalid] = useState(false);
  const navigate = useNavigate();
  const id = useId();

  function submit(event: FormEvent) {
    event.preventDefault();
    const query = text.trim().replace(/\s+/g, " ");
    if (!/[\p{L}\p{N}]/u.test(query)) {
      setIsInvalid(true);
      return;
    }
    setIsInvalid(false);
    void navigate(`${action}?${new URLSearchParams({ q: query })}`);
  }

  return (
    <form role="search" aria-label={name} onSubmit={submit} className="flex max-w-2xl flex-col gap-2">
      <label htmlFor={`${id}-input`} className="text-sm font-medium">
        {label}
      </label>
      <div className="flex gap-2">
        <input
          id={`${id}-input`}
          type="search"
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={MAX_QUERY_LENGTH}
          autoComplete="off"
          enterKeyHint="search"
          placeholder={placeholder}
          aria-invalid={isInvalid}
          aria-describedby={isInvalid ? `${id}-error` : undefined}
          className="min-h-12 min-w-0 flex-1 rounded-xl border border-fg-muted/60 bg-surface px-4 text-fg placeholder:text-fg-muted"
        />
        <button
          type="submit"
          className="flex min-h-12 shrink-0 items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90"
        >
          <Icon name="search" />
          Search
        </button>
      </div>
      {isInvalid && (
        <p id={`${id}-error`} role="alert" className="text-sm text-ember">
          Type at least one letter or digit.
        </p>
      )}
    </form>
  );
}
