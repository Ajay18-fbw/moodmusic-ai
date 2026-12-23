import { useEffect } from "react";

import type { Player } from "./context";

const SEEK_S = 5;
/** Elements that use these keys themselves. */
const TYPING = "input, textarea, select, [contenteditable='true']";
const PRESSABLE = "button, a, summary, [role='button']";

/** Space, arrows, N and P (FR-PLY-06). They can be switched off, as WCAG 2.1.4 asks for letter keys. */
export function useShortcuts({ shortcutsOn, current, index, queue, toggle, next, previous, seekBy }: Player) {
  const isActive = shortcutsOn && current !== null;
  const hasNext = index + 1 < queue.length;

  useEffect(() => {
    if (!isActive) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest(TYPING)) return;
      if (event.key === " ") {
        if (target?.closest(PRESSABLE) || event.repeat) return;
        toggle();
      } else if (event.key === "ArrowRight") seekBy(SEEK_S);
      else if (event.key === "ArrowLeft") seekBy(-SEEK_S);
      else if (event.key.toLowerCase() === "n" && hasNext) next();
      else if (event.key.toLowerCase() === "p") previous();
      else return;
      event.preventDefault();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [hasNext, isActive, next, previous, seekBy, toggle]);
}
