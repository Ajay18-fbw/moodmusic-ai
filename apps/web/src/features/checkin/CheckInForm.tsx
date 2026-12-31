import { type FormEvent, type ReactNode, useId, useState } from "react";

import type { Checkin, CheckinRequest } from "../../api/client";
import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { FormError } from "../account/FormParts";
import { Chips, Scale } from "./Chips";
import { MoodPicker } from "./MoodPicker";
import { ACTIVITIES, type Activity, type Goal, GOALS, MOOD_LABELS, type MoodLabel, type Point } from "./words";

const MAX_NOTE_LENGTH = 500;

interface Draft {
  now: Point | null;
  labels: MoodLabel[];
  goal: Goal | null;
  target: Point | null;
  energy: number | null;
  stress: number | null;
  focus: number | null;
  activity: Activity | null;
  note: string;
}

const EMPTY: Draft = {
  now: null,
  labels: [],
  goal: null,
  target: null,
  energy: null,
  stress: null,
  focus: null,
  activity: null,
  note: "",
};

function draftOf(checkin: Checkin): Draft {
  const { valence, arousal, desired, note, labels, energy, stress, focus, activity } = checkin;
  return {
    now: { valence, arousal },
    labels,
    goal: desired.goal ?? null,
    target:
      typeof desired.valence === "number" && typeof desired.arousal === "number"
        ? { valence: desired.valence, arousal: desired.arousal }
        : null,
    energy,
    stress,
    focus,
    activity,
    note: note ?? "",
  };
}

function toRequest(draft: Draft, now: Point): CheckinRequest {
  const { labels, goal, target, energy, stress, focus, activity, note } = draft;
  const desired = goal || target ? { goal, valence: target?.valence ?? null, arousal: target?.arousal ?? null } : null;
  return { ...now, labels, desired, energy, stress, focus, activity, note: note.trim() || null };
}

interface CheckInFormProps {
  /** The check-in to correct. Leave out for a new one. */
  initial?: Checkin;
  /** False where the server has no key to encrypt notes with. */
  canSaveNotes: boolean;
  onSubmit: (body: CheckinRequest) => void;
  /** The end of the form: the submit button, or why nothing can be saved. */
  children: ReactNode;
}

export function CheckInForm({ initial, canSaveNotes, onSubmit, children }: CheckInFormProps) {
  const id = useId();
  const [draft, setDraft] = useState(() => (initial ? draftOf(initial) : EMPTY));
  const [isMissingPoint, setIsMissingPoint] = useState(false);
  const change = (changes: Partial<Draft>) => setDraft((old) => ({ ...old, ...changes }));

  function submit(event: FormEvent) {
    event.preventDefault();
    setIsMissingPoint(!draft.now);
    if (draft.now) onSubmit(toRequest(draft, draft.now));
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-8">
      <section aria-labelledby={`${id}-now`} className="flex flex-col gap-4">
        <h2 id={`${id}-now`} className="font-display text-2xl font-semibold">
          How do you feel?
        </h2>
        <MoodPicker label="How you feel" value={draft.now} onChange={(now) => change({ now })} />
        <Chips
          legend="Words that fit (optional)"
          choices={MOOD_LABELS}
          selected={draft.labels}
          onToggle={(label) =>
            change({
              labels: draft.labels.includes(label)
                ? draft.labels.filter((other) => other !== label)
                : [...draft.labels, label],
            })
          }
        />
      </section>

      <section aria-labelledby={`${id}-want`} className="flex flex-col gap-4">
        <h2 id={`${id}-want`} className="font-display text-2xl font-semibold">
          What do you want from music now?
        </h2>
        <Chips
          legend="Choose one (optional)"
          choices={GOALS}
          selected={draft.goal ? [draft.goal] : []}
          onToggle={(goal) => change({ goal: goal === draft.goal ? null : goal })}
        />
      </section>

      <details className="group rounded-2xl border border-line bg-surface p-5">
        <summary className="min-h-6 cursor-pointer font-medium">Add more (optional)</summary>
        <div className="flex flex-col gap-6 pt-5">
          <div className="flex flex-col gap-3">
            <h3 className="text-sm font-medium">How you want to feel</h3>
            <MoodPicker label="How you want to feel" value={draft.target} onChange={(target) => change({ target })} />
            {draft.target && (
              <button type="button" onClick={() => change({ target: null })} className={QUIET_BUTTON}>
                Remove this point
              </button>
            )}
          </div>
          <Scale name="Energy" value={draft.energy} onChange={(energy) => change({ energy })} />
          <Scale name="Stress" value={draft.stress} onChange={(stress) => change({ stress })} />
          <Scale name="Focus" value={draft.focus} onChange={(focus) => change({ focus })} />
          <Chips
            legend="What are you doing?"
            choices={ACTIVITIES}
            selected={draft.activity ? [draft.activity] : []}
            onToggle={(activity) => change({ activity: activity === draft.activity ? null : activity })}
          />
          {canSaveNotes && (
            <div className="flex flex-col gap-2">
              <label htmlFor={`${id}-note`} className="text-sm font-medium">
                Note
              </label>
              <textarea
                id={`${id}-note`}
                rows={3}
                maxLength={MAX_NOTE_LENGTH}
                value={draft.note}
                onChange={(event) => change({ note: event.target.value })}
                aria-describedby={`${id}-note-hint`}
                className="max-w-lg rounded-xl border border-fg-muted/60 bg-ink px-4 py-3"
              />
              <p id={`${id}-note-hint`} className="text-sm text-fg-muted">
                Up to {MAX_NOTE_LENGTH} characters. Notes are stored encrypted.
              </p>
            </div>
          )}
        </div>
      </details>

      <FormError>{isMissingPoint && !draft.now && "First mark how you feel on the field above."}</FormError>
      {children}
    </form>
  );
}
