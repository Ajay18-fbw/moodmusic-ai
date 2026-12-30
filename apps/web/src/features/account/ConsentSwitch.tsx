import { useId } from "react";

interface ConsentSwitchProps {
  label: string;
  explanation: string;
  isOn: boolean;
  isBusy?: boolean;
  onChange: (isOn: boolean) => void;
}

export function ConsentSwitch({ label, explanation, isOn, isBusy = false, onChange }: ConsentSwitchProps) {
  const id = useId();
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex max-w-prose flex-col gap-1">
        <span id={`${id}-label`} className="font-medium">
          {label}
        </span>
        <span id={`${id}-explanation`} className="text-sm text-fg-muted">
          {explanation}
        </span>
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={isOn}
        aria-labelledby={`${id}-label`}
        aria-describedby={`${id}-explanation`}
        aria-disabled={isBusy}
        onClick={() => !isBusy && onChange(!isOn)}
        className="group flex min-h-11 shrink-0 items-center gap-2 aria-disabled:opacity-60"
      >
        <span aria-hidden="true" className="w-7 text-right text-sm">
          {isOn ? "On" : "Off"}
        </span>
        <span className="flex h-7 w-12 items-center rounded-full border border-fg-muted/60 p-0.5 transition-colors group-aria-checked:border-tide group-aria-checked:bg-tide">
          <span className="size-5 rounded-full bg-fg-muted transition-transform group-aria-checked:translate-x-5 group-aria-checked:bg-ink" />
        </span>
      </button>
    </div>
  );
}
