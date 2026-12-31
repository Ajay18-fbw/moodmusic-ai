import { type ReactNode, useState } from "react";
import { Link, useLocation } from "react-router";

import type { Checkin } from "../../api/client";
import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { ConsentChoice, useConsents } from "../account/ConsentChoice";
import { FormError, formMessage, SubmitButton } from "../account/FormParts";
import { useSession } from "../account/session";
import { SignInLinks } from "../account/SignInLinks";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { SupportLink } from "../support/SupportLink";
import { useAddCheckin, useCheckinOptions } from "./api";
import { CheckInForm } from "./CheckInForm";
import { describePoint, GOALS, labelOf } from "./words";

export function CheckInPage() {
  useDocumentTitle("Check-in");
  const session = useSession();
  const location = useLocation();
  return (
    <div className="flex max-w-3xl flex-col gap-8">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Check-in</h1>
        <p className="max-w-prose text-fg-muted">
          One mark on the field is enough. Suggestions that fit your check-in are still to come.
        </p>
        <p className="flex flex-wrap gap-x-6">
          {session.status === "signed-in" && (
            <Link to="/check-in/past" className="flex min-h-11 items-center text-tide underline">
              Past check-ins
            </Link>
          )}
          <SupportLink />
        </p>
      </header>
      {session.status === "restoring" && <p className="text-fg-muted">Checking who is signed in…</p>}
      {session.status === "signed-out" && (
        <CheckInForm canSaveNotes={false} onSubmit={() => undefined}>
          <NotSaved>
            <p>Nothing you mark here leaves this page. To keep your check-ins, you need an account.</p>
            <SignInLinks from={location} />
          </NotSaved>
        </CheckInForm>
      )}
      {session.status === "signed-in" && <OwnCheckIn />}
    </div>
  );
}

function NotSaved({ children }: { children: ReactNode }) {
  return <div className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-5">{children}</div>;
}

function OwnCheckIn() {
  const consents = useConsents();
  const options = useCheckinOptions(true);
  const saving = useAddCheckin();
  const [saved, setSaved] = useState<Checkin | null>(null);
  const isSavingOn = consents.data?.consents.some(({ purpose, granted }) => purpose === "mood_tracking" && granted);

  if (saved) return <Saved checkin={saved} onAgain={() => setSaved(null)} />;
  return (
    <CheckInForm
      canSaveNotes={options.data?.can_save_notes ?? false}
      onSubmit={(body) => isSavingOn && !saving.isPending && saving.mutate(body, { onSuccess: setSaved })}
    >
      {consents.isPending && <p className="text-fg-muted">Loading your choices…</p>}
      {consents.isError && (
        <p role="alert" className="text-ember">
          Your privacy choices could not be loaded, so nothing can be saved. Reload the page to try again.
        </p>
      )}
      {consents.data && !isSavingOn && (
        <NotSaved>
          <p>Saving is off, so nothing you mark here leaves this page.</p>
          <ConsentChoice purpose="mood_tracking" answers={consents.data} />
        </NotSaved>
      )}
      {isSavingOn && (
        <div className="flex flex-col items-start gap-3">
          <FormError>{saving.isError && formMessage(saving.error)}</FormError>
          <SubmitButton isBusy={saving.isPending}>Save check-in</SubmitButton>
        </div>
      )}
    </CheckInForm>
  );
}

/** The form that had the focus is gone. */
function takeFocus(heading: HTMLElement | null) {
  heading?.focus();
}

function Saved({ checkin, onAgain }: { checkin: Checkin; onAgain: () => void }) {
  const { goal } = checkin.desired;
  return (
    <section aria-labelledby="saved-heading" className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-5">
      <h2
        id="saved-heading"
        tabIndex={-1}
        ref={takeFocus}
        className="font-display text-2xl font-semibold outline-none"
      >
        Check-in saved
      </h2>
      <p>
        {describePoint(checkin)}.{goal && ` You want: ${labelOf(GOALS, goal).toLowerCase()}.`}
      </p>
      <div className="flex flex-wrap gap-3">
        <Link
          to="/discover/music"
          className="flex min-h-11 items-center rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90"
        >
          Find music to play
        </Link>
        <Link to="/check-in/past" className={`flex items-center ${QUIET_BUTTON}`}>
          See past check-ins
        </Link>
        <button type="button" onClick={onAgain} className={QUIET_BUTTON}>
          Check in again
        </button>
      </div>
    </section>
  );
}
