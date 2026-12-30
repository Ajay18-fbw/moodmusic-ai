import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Navigate } from "react-router";

import { useDocumentTitle } from "../songs/useDocumentTitle";
import { ALL_OFF, CONSENTS } from "./consents";
import { ConsentSwitch } from "./ConsentSwitch";
import { FormError, formMessage, SubmitButton } from "./FormParts";
import { useReturnTo } from "./returnTo";
import { finishWelcome, useSession } from "./session";

/** Asks for the privacy choices once, after sign-up. Leaving without an answer stores nothing. */
export function WelcomePage() {
  useDocumentTitle("Welcome");
  const session = useSession();
  const returnTo = useReturnTo();
  const [choices, setChoices] = useState(ALL_OFF);
  const saving = useMutation({ mutationFn: () => finishWelcome(choices) });

  if (session.status === "restoring") return <p className="text-fg-muted">Checking who is signed in…</p>;
  if (session.status !== "signed-in") return <Navigate to="/sign-in" state={{ from: returnTo }} replace />;
  if (session.user.onboarding_completed) return <Navigate to={returnTo} state={returnTo.state} replace />;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!saving.isPending) saving.mutate();
  }

  return (
    <div className="flex max-w-2xl flex-col gap-8">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">
          {session.user.display_name ? `Welcome, ${session.user.display_name}` : "Welcome"}
        </h1>
        <p className="text-fg-muted">
          Three choices about your data. Everything is off, and MoodMusic works fine that way. You can change your mind at
          any time in Settings.
        </p>
      </header>
      <form onSubmit={submit} className="flex flex-col gap-6">
        <div className="flex flex-col gap-6 rounded-2xl border border-line bg-surface p-5">
          {CONSENTS.map(({ purpose, label, explanation }) => (
            <ConsentSwitch
              key={purpose}
              label={label}
              explanation={explanation}
              isOn={choices[purpose]}
              onChange={(isOn) => setChoices({ ...choices, [purpose]: isOn })}
            />
          ))}
        </div>
        <p className="text-sm text-fg-muted">
          Check-ins, patterns and suggestions are not built yet. Your choices count from the day they arrive.
        </p>
        <FormError>{saving.isError && formMessage(saving.error)}</FormError>
        <SubmitButton isBusy={saving.isPending}>Save and continue</SubmitButton>
      </form>
    </div>
  );
}
