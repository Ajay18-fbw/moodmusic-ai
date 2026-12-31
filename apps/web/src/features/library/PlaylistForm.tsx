import { type FormEvent, type ReactNode, useId, useState } from "react";

import { fieldErrors, FormError, formMessage, SubmitButton, TextField } from "../account/FormParts";

export interface PlaylistDetails {
  name: string;
  description: string;
}

interface PlaylistFormProps {
  label: string;
  submitLabel: string;
  initial?: PlaylistDetails;
  isBusy: boolean;
  error: Error | null;
  onSubmit: (details: PlaylistDetails) => void;
  /** More buttons next to the submit button. */
  children?: ReactNode;
}

export function PlaylistForm({ label, submitLabel, initial, isBusy, error, onSubmit, children }: PlaylistFormProps) {
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const id = useId();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!isBusy) onSubmit({ name, description });
  }

  return (
    <form aria-label={label} onSubmit={submit} className="flex w-full max-w-md flex-col gap-4">
      <TextField
        label="Name"
        required
        maxLength={100}
        value={name}
        onChange={(event) => setName(event.target.value)}
        error={fieldErrors(error).name}
      />
      <div className="flex flex-col gap-2">
        <label htmlFor={id} className="text-sm font-medium">
          Description (optional)
        </label>
        <textarea
          id={id}
          rows={2}
          maxLength={500}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          className="rounded-xl border border-fg-muted/60 bg-surface px-4 py-3 text-fg"
        />
      </div>
      <FormError>{error && formMessage(error)}</FormError>
      <div className="flex flex-wrap items-center gap-3">
        <SubmitButton isBusy={isBusy}>{submitLabel}</SubmitButton>
        {children}
      </div>
    </form>
  );
}
