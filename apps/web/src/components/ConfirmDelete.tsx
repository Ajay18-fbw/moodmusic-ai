import type { UseMutationResult } from "@tanstack/react-query";
import { useState } from "react";

export const QUIET_BUTTON =
  "min-h-11 w-fit rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised disabled:opacity-60";

interface ConfirmDeleteProps {
  label: string;
  confirm?: string;
  warning: string;
  failure: string;
  deletion: UseMutationResult<unknown, Error, void>;
}

/** Deletes everything of one kind, after a second question. */
export function ConfirmDelete({ label, confirm = "Delete everything", warning, failure, deletion }: ConfirmDeleteProps) {
  const [isAsking, setIsAsking] = useState(false);
  if (!isAsking) {
    return (
      <button type="button" onClick={() => setIsAsking(true)} className={QUIET_BUTTON}>
        {label}…
      </button>
    );
  }
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-3">
      <p>{warning}</p>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => deletion.mutate(undefined, { onSuccess: () => setIsAsking(false) })}
          disabled={deletion.isPending}
          className="min-h-11 rounded-xl border border-ember px-4 font-medium text-ember transition-colors hover:bg-raised disabled:opacity-60"
        >
          {confirm}
        </button>
        <button type="button" onClick={() => setIsAsking(false)} className={QUIET_BUTTON}>
          Keep it
        </button>
      </div>
      {deletion.isError && (
        <p role="alert" className="text-sm text-ember">
          {failure}
        </p>
      )}
    </div>
  );
}
