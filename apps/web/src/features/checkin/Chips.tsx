import type { ReactNode } from "react";

import type { Choice } from "./words";

const CHIP =
  "min-h-11 min-w-11 rounded-xl border border-fg-muted/60 px-4 text-sm font-medium transition-colors hover:bg-raised aria-pressed:border-fg aria-pressed:bg-fg aria-pressed:text-ink";

interface ChipsProps<T> {
  legend: ReactNode;
  choices: readonly Choice<T>[];
  selected: readonly T[];
  /** Called with the tapped value, whether it was selected or not. */
  onToggle: (value: T) => void;
}

/** Optional answers: tapping a selected one takes it back. */
export function Chips<T extends string | number>({ legend, choices, selected, onToggle }: ChipsProps<T>) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {choices.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            aria-pressed={selected.includes(value)}
            onClick={() => onToggle(value)}
            className={CHIP}
          >
            {label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

const SCALE: readonly Choice<number>[] = [1, 2, 3, 4, 5].map((value) => ({ value, label: String(value) }));

interface ScaleProps {
  name: string;
  value: number | null;
  onChange: (value: number | null) => void;
}

export function Scale({ name, value, onChange }: ScaleProps) {
  return (
    <Chips
      legend={
        <>
          {name} <span className="font-normal text-fg-muted">(1 is low, 5 is high)</span>
        </>
      }
      choices={SCALE}
      selected={value === null ? [] : [value]}
      onToggle={(tapped) => onChange(tapped === value ? null : tapped)}
    />
  );
}
