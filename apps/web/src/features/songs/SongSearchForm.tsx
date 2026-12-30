import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { useNavigate } from "react-router";

import { Icon } from "../../components/Icon";
import { type Suggestion, type SuggestionSource, useSuggestions } from "./suggestions";

const MAX_QUERY_LENGTH = 120; // API_SPECIFICATION.md section 5.12

/**
 * Searches on submit, because a live MusicBrainz search can take several seconds. While typing, it
 * offers songs that are found at once (an ARIA combobox with a list).
 */
export function SongSearchForm({
  initialQuery = "",
  action = "/discover",
  suggest = "songs",
  name = "Songs",
  label = "Song title, artist or both",
  placeholder = "Tum Hi Ho Arijit Singh",
}: {
  initialQuery?: string;
  /** Page that shows the results; it reads the search from `?q=`. */
  action?: string;
  /** What to offer while typing. */
  suggest?: SuggestionSource;
  name?: string;
  label?: string;
  placeholder?: string;
}) {
  const [text, setText] = useState(initialQuery);
  const [isInvalid, setIsInvalid] = useState(false);
  const navigate = useNavigate();
  const id = useId();
  const [isOpen, setIsOpen] = useState(false);
  const [active, setActive] = useState(-1); // -1: the typed text itself
  const suggestions = useSuggestions(suggest, text, isOpen);
  const isListShown = suggestions.length > 0;
  const activeSuggestion = suggestions[active];

  function close() {
    setIsOpen(false);
    setActive(-1);
  }

  function open(suggestion: Suggestion) {
    close();
    void navigate(suggestion.path, { state: { query: text.trim() } });
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.nativeEvent.isComposing) return; // the keys belong to the input method
    if (event.key === "Escape" && isListShown) {
      event.preventDefault(); // keep the text; a second Escape clears it
      close();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setIsOpen(true);
      const places = suggestions.length + 1;
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = ((active + 1 + step + places) % places) - 1;
      setActive(next);
      // The player bar can cover the end of the list.
      document.getElementById(`${id}-${next}`)?.scrollIntoView?.({ block: "nearest" });
    } else if (event.key === "Enter" && activeSuggestion) {
      event.preventDefault();
      open(activeSuggestion);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const query = text.trim().replace(/\s+/g, " ");
    if (!/[\p{L}\p{N}]/u.test(query)) {
      setIsInvalid(true);
      return;
    }
    setIsInvalid(false);
    close();
    void navigate(`${action}?${new URLSearchParams({ q: query })}`);
  }

  return (
    <form role="search" aria-label={name} onSubmit={submit} className="flex max-w-2xl flex-col gap-2">
      <label htmlFor={`${id}-input`} className="text-sm font-medium">
        {label}
      </label>
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <input
            id={`${id}-input`}
            type="search"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={isListShown}
            aria-controls={`${id}-list`}
            aria-activedescendant={activeSuggestion ? `${id}-${active}` : undefined}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setIsOpen(true);
              setActive(-1);
            }}
            onKeyDown={onKeyDown}
            onBlur={close}
            maxLength={MAX_QUERY_LENGTH}
            autoComplete="off"
            enterKeyHint="search"
            placeholder={placeholder}
            aria-invalid={isInvalid}
            aria-describedby={isInvalid ? `${id}-error` : undefined}
            className="min-h-12 w-full rounded-xl border border-fg-muted/60 bg-surface px-4 text-fg placeholder:text-fg-muted"
          />
          <ul
            id={`${id}-list`}
            role="listbox"
            aria-label="Suggestions"
            hidden={!isListShown}
            className="absolute inset-x-0 top-full z-20 mt-2 overflow-hidden rounded-xl border border-line bg-raised shadow-xl"
          >
            {suggestions.map((suggestion, index) => (
              // The keyboard works through the input, which keeps the focus.
              // eslint-disable-next-line jsx-a11y/click-events-have-key-events
              <li
                key={suggestion.id}
                id={`${id}-${index}`}
                role="option"
                aria-selected={index === active}
                onMouseDown={(event) => event.preventDefault()}
                onMouseMove={() => setActive(index)}
                onClick={() => open(suggestion)}
                className={`flex min-h-11 scroll-mb-40 cursor-pointer flex-col justify-center border-l-2 px-4 py-2 ${index === active ? "border-ember bg-surface" : "border-transparent"}`}
              >
                <span className="truncate font-medium">
                  <bdi>{suggestion.title}</bdi>
                </span>
                <span className="truncate text-sm text-fg-muted">
                  <bdi>{suggestion.artist}</bdi>
                </span>
              </li>
            ))}
          </ul>
        </div>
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
