import { type KeyboardEvent, type PointerEvent, useRef } from "react";

import { MoodFieldArt } from "../../components/MoodField";
import { describeEnergy, describePleasantness, describePoint, type Point } from "./words";

const KEY_STEP = 0.1;
const CENTRE: Point = { valence: 0, arousal: 0 };

function onScale(value: number): number {
  return Math.round(Math.min(1, Math.max(-1, value)) * 100) / 100;
}

interface MoodPickerProps {
  /** What the point means, for example "How you feel". */
  label: string;
  value: Point | null;
  onChange: (point: Point) => void;
}

/**
 * The Mood Field to pick a point on. The pointer moves both values at once. For the keyboard and
 * screen readers there are two sliders: left and right always move pleasantness, up and down
 * always move energy, and the focus goes to the slider that moved, so that its value is read out.
 */
export function MoodPicker({ label, value, onChange }: MoodPickerProps) {
  const pleasantness = useRef<HTMLInputElement>(null);
  const energy = useRef<HTMLInputElement>(null);
  const point = value ?? CENTRE;

  function follow(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    onChange({
      valence: onScale((2 * (event.clientX - box.left)) / box.width - 1),
      arousal: onScale(1 - (2 * (event.clientY - box.top)) / box.height),
    });
  }

  function handleKey(event: KeyboardEvent) {
    const step = { ArrowLeft: -KEY_STEP, ArrowRight: KEY_STEP, ArrowDown: -KEY_STEP, ArrowUp: KEY_STEP }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      onChange({ ...point, valence: onScale(point.valence + step) });
      pleasantness.current?.focus();
    } else {
      onChange({ ...point, arousal: onScale(point.arousal + step) });
      energy.current?.focus();
    }
  }

  const slider = { min: -1, max: 1, step: 0.01, className: "sr-only", onKeyDown: handleKey } as const;
  return (
    <div className="flex max-w-lg flex-col gap-2">
      <div
        role="group"
        aria-label={label}
        className="relative isolate aspect-[4/3] cursor-crosshair touch-none overflow-hidden rounded-3xl border border-line bg-surface select-none has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ember"
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          follow(event);
        }}
        onPointerMove={(event) => event.buttons === 1 && follow(event)}
      >
        <MoodFieldArt />
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 text-sm font-medium">
          <span className="absolute top-3 left-4">Tense</span>
          <span className="absolute top-3 right-4">Excited</span>
          <span className="absolute bottom-3 left-4">Low</span>
          <span className="absolute right-4 bottom-3">Relaxed</span>
        </div>
        {value && (
          <span
            aria-hidden="true"
            className="pointer-events-none absolute size-7 -translate-1/2 rounded-full border-4 border-ink bg-fg shadow-lg ring-2 ring-fg"
            style={{ left: `${50 * (value.valence + 1)}%`, top: `${50 * (1 - value.arousal)}%` }}
          />
        )}
        <input
          {...slider}
          type="range"
          ref={pleasantness}
          aria-label="Pleasantness"
          aria-valuetext={value ? `${describePleasantness(value)}, ${value.valence}` : "not set"}
          value={point.valence}
          onChange={(event) => onChange({ ...point, valence: onScale(Number(event.target.value)) })}
        />
        <input
          {...slider}
          type="range"
          ref={energy}
          aria-label="Energy"
          aria-valuetext={value ? `${describeEnergy(value)}, ${value.arousal}` : "not set"}
          value={point.arousal}
          onChange={(event) => onChange({ ...point, arousal: onScale(Number(event.target.value)) })}
        />
      </div>
      <p className="text-sm text-fg-muted">
        {value ? describePoint(value) : "Tap or drag on the field, or use the arrow keys."}
      </p>
    </div>
  );
}
