import { type InputHTMLAttributes, type ReactNode, useId, useState } from "react";

import { ApiError } from "../../api/client";

export type FieldErrors = Partial<Record<string, string>>;

/** The API names the field and gives a message for each invalid value. */
export function fieldErrors(error: unknown): FieldErrors {
  if (!(error instanceof ApiError) || error.status !== 422) return {};
  const found: FieldErrors = {};
  const listed = error.problem?.errors;
  if (!Array.isArray(listed)) return found;
  for (const item of listed as { loc?: unknown[]; msg?: string; code?: string }[]) {
    const field = item.loc?.[1];
    if (typeof field !== "string") continue;
    found[field] ??= field === "email" ? "Type a full email address." : (item.msg ?? "Check this value.");
  }
  return found;
}

export function formMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return "MoodMusic is not reachable. Check your connection, then try again.";
  if (error.status === 422) return "Something above needs a change.";
  if (error.status === 429) {
    const wait = error.retryAfterSeconds;
    if (wait === null) return "Too many attempts. Wait a moment, then try again.";
    return wait > 90
      ? `Too many attempts. Try again in about ${Math.ceil(wait / 60)} minutes.`
      : `Too many attempts. Try again in ${wait} seconds.`;
  }
  return error.problem?.detail ?? "Something went wrong on our side. Try again in a moment.";
}

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  hint?: string;
  error: string | undefined;
  children?: ReactNode;
}

export function TextField({ label, hint, error, children, ...input }: TextFieldProps) {
  const id = useId();
  const describedBy = [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(" ");
  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <div className="flex gap-2">
        <input
          {...input}
          id={id}
          aria-invalid={error !== undefined}
          aria-describedby={describedBy || undefined}
          className="min-h-12 min-w-0 flex-1 rounded-xl border border-fg-muted/60 bg-surface px-4 text-fg placeholder:text-fg-muted"
        />
        {children}
      </div>
      {error && (
        <p id={`${id}-error`} className="text-sm text-ember">
          {error}
        </p>
      )}
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-fg-muted">
          {hint}
        </p>
      )}
    </div>
  );
}

export function PasswordField(props: Omit<TextFieldProps, "type" | "children">) {
  const [isVisible, setIsVisible] = useState(false);
  return (
    <TextField {...props} type={isVisible ? "text" : "password"}>
      <button
        type="button"
        onClick={() => setIsVisible(!isVisible)}
        className="min-h-12 w-18 rounded-xl border border-fg-muted/60 text-sm font-medium transition-colors hover:bg-raised"
      >
        {isVisible ? "Hide" : "Show"}
        <span className="sr-only"> password</span>
      </button>
    </TextField>
  );
}

export function SubmitButton({ isBusy, children }: { isBusy: boolean; children: ReactNode }) {
  return (
    <button
      type="submit"
      aria-disabled={isBusy}
      className="min-h-12 rounded-xl bg-ember px-5 font-medium text-ink transition-opacity hover:opacity-90 aria-disabled:opacity-60"
    >
      {children}
    </button>
  );
}

export function FormError({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="text-sm text-ember empty:hidden">
      {children}
    </div>
  );
}
