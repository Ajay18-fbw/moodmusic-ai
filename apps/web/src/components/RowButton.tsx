import type { ComponentProps } from "react";

import { Icon, type IconName } from "./Icon";

interface RowButtonProps extends Omit<ComponentProps<"button">, "children" | "className" | "type"> {
  icon: IconName;
  label: string;
}

/** A round icon button at the end of a list row. */
export function RowButton({ icon, label, ...button }: RowButtonProps) {
  return (
    <button
      {...button}
      type="button"
      aria-label={label}
      className="grid size-11 shrink-0 place-items-center rounded-full text-fg-muted transition-colors hover:bg-raised hover:text-fg aria-pressed:text-ember disabled:opacity-40"
    >
      <Icon name={icon} />
    </button>
  );
}
