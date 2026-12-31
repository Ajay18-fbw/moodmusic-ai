import { type ReactNode, useState } from "react";
import { Link, useLocation } from "react-router";

import type { Checkin } from "../../api/client";
import { ConfirmDelete, QUIET_BUTTON } from "../../components/ConfirmDelete";
import { ConsentChoice, useConsents } from "../account/ConsentChoice";
import { FormError, formMessage, SubmitButton } from "../account/FormParts";
import { useSession } from "../account/session";
import { SignInLinks } from "../account/SignInLinks";
import { formatTime, groupByDay } from "../songs/format";
import { SongProblem } from "../songs/SongProblem";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { SupportLink } from "../support/SupportLink";
import { useChangeCheckin, useCheckinOptions, useCheckins, useDeleteAllCheckins, useDeleteCheckin } from "./api";
import { CheckInForm } from "./CheckInForm";
import { ACTIVITIES, describePoint, GOALS, labelOf, MOOD_LABELS } from "./words";

export function PastCheckInsPage() {
  useDocumentTitle("Past check-ins");
  const session = useSession();
  const location = useLocation();
  return (
    <div className="flex max-w-3xl flex-col gap-6">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Past check-ins</h1>
        <p className="max-w-prose text-fg-muted">Only you can see these. You can correct or delete any of them.</p>
        <p className="flex flex-wrap gap-x-6">
          <Link to="/check-in" className="flex min-h-11 items-center text-tide underline">
            New check-in
          </Link>
          <SupportLink />
        </p>
      </header>
      {session.status === "restoring" && <p className="text-fg-muted">Checking who is signed in…</p>}
      {session.status === "signed-out" && (
        <>
          <p>Sign in to see your check-ins.</p>
          <SignInLinks from={location} />
        </>
      )}
      {session.status === "signed-in" && <PastCheckIns />}
    </div>
  );
}

function PastCheckIns() {
  const query = useCheckins();
  const consents = useConsents();
  const deletion = useDeleteAllCheckins();
  const checkins = query.data?.pages.flatMap((page) => page.items) ?? [];
  const isSavingOn = consents.data?.consents.some(({ purpose, granted }) => purpose === "mood_tracking" && granted);

  let list: ReactNode;
  if (query.isPending) {
    list = (
      <p role="status" className="text-fg-muted">
        Loading your check-ins.
      </p>
    );
  } else if (query.isError && checkins.length === 0) {
    list = <SongProblem error={query.error} onRetry={() => void query.refetch()} />;
  } else if (checkins.length === 0) {
    list = <p role="status">No check-ins are saved.</p>;
  } else {
    list = groupByDay(checkins, (checkin) => checkin.created_at).map(({ day, items }) => (
      <section key={day} aria-label={day} className="flex flex-col gap-1">
        <h2 className="font-display text-xl font-semibold">{day}</h2>
        <ul className="divide-y divide-line border-y border-line">
          {items.map((checkin) => (
            <Entry key={checkin.id} checkin={checkin} canCorrect={isSavingOn ?? false} />
          ))}
        </ul>
      </section>
    ));
  }

  return (
    <>
      {consents.data && !isSavingOn && (
        <div className="rounded-2xl border border-line bg-surface p-5">
          <ConsentChoice purpose="mood_tracking" answers={consents.data} />
        </div>
      )}
      {list}
      {query.isFetchNextPageError && (
        <p role="alert" className="text-sm text-ember">
          The next check-ins did not load. Try again.
        </p>
      )}
      {query.hasNextPage && (
        <button
          type="button"
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
          className={QUIET_BUTTON}
        >
          {query.isFetchingNextPage ? "Loading" : "Show more"}
        </button>
      )}
      {checkins.length > 0 && (
        <ConfirmDelete
          label="Delete all check-ins"
          warning="This deletes every check-in you saved. It cannot be undone."
          failure="Your check-ins were not deleted. Try again."
          deletion={deletion}
        />
      )}
    </>
  );
}

function details({ labels, energy, stress, focus, activity, desired }: Checkin): string[] {
  const scales = { Energy: energy, Stress: stress, Focus: focus };
  return [
    labels.map((label) => labelOf(MOOD_LABELS, label)).join(", "),
    desired.goal ? `Wanted: ${labelOf(GOALS, desired.goal).toLowerCase()}` : "",
    typeof desired.valence === "number" && typeof desired.arousal === "number"
      ? `Wanted to feel: ${describePoint({ valence: desired.valence, arousal: desired.arousal }).toLowerCase()}`
      : "",
    Object.entries(scales)
      .filter(([, value]) => value !== null)
      .map(([name, value]) => `${name} ${value} of 5`)
      .join(", "),
    activity ? `Doing: ${labelOf(ACTIVITIES, activity).toLowerCase()}` : "",
  ].filter(Boolean);
}

/** For a part that replaces the one that had the focus. */
function takeFocus(element: HTMLElement | null) {
  element?.focus();
}

function Entry({ checkin, canCorrect }: { checkin: Checkin; canCorrect: boolean }) {
  const [isEditing, setIsEditing] = useState<boolean | null>(null); // null: not opened yet
  const deletion = useDeleteCheckin();
  const time = formatTime(checkin.created_at);
  const quiet =
    "min-h-11 shrink-0 rounded-xl px-3 text-sm text-fg-muted transition-colors hover:bg-raised hover:text-fg disabled:opacity-60";

  if (isEditing) {
    return (
      <li aria-label={`Correct the check-in of ${time}`} tabIndex={-1} ref={takeFocus} className="py-5 outline-none">
        <Correction checkin={checkin} onDone={() => setIsEditing(false)} />
      </li>
    );
  }
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex items-start gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="font-medium">{describePoint(checkin)}</span>
          <span className="text-sm text-fg-muted">{time}</span>
          {details(checkin).map((line) => (
            <span key={line} className="text-sm text-fg-muted">
              {line}
            </span>
          ))}
          {checkin.note && <p className="max-w-prose break-words whitespace-pre-wrap">{checkin.note}</p>}
          {checkin.is_note_unreadable && (
            <p className="text-sm text-fg-muted">This note cannot be read, because its encryption key is missing.</p>
          )}
        </div>
        {canCorrect && (
          <button
            type="button"
            ref={isEditing === false ? takeFocus : null}
            onClick={() => setIsEditing(true)}
            aria-label={`Correct the check-in of ${time}`}
            className={quiet}
          >
            Correct
          </button>
        )}
        <button
          type="button"
          onClick={() => deletion.mutate(checkin.id)}
          disabled={deletion.isPending}
          aria-label={`Delete the check-in of ${time}`}
          className={quiet}
        >
          Delete
        </button>
      </div>
      {deletion.isError && (
        <p role="alert" className="text-sm text-ember">
          This check-in was not deleted. Try again.
        </p>
      )}
    </li>
  );
}

function Correction({ checkin, onDone }: { checkin: Checkin; onDone: () => void }) {
  const options = useCheckinOptions(true);
  const saving = useChangeCheckin(checkin.id);
  const canSaveNotes = options.data?.can_save_notes ?? false;
  return (
    <CheckInForm
      initial={checkin}
      canSaveNotes={canSaveNotes}
      onSubmit={({ note, ...rest }) => {
        // An unreadable note stays as it is, unless it is replaced.
        const sendsNote = canSaveNotes && (note !== null || !checkin.is_note_unreadable);
        if (!saving.isPending) saving.mutate(sendsNote ? { ...rest, note: note ?? null } : rest, { onSuccess: onDone });
      }}
    >
      <FormError>{saving.isError && formMessage(saving.error)}</FormError>
      <div className="flex flex-wrap gap-3">
        <SubmitButton isBusy={saving.isPending}>Save the correction</SubmitButton>
        <button type="button" onClick={onDone} className={QUIET_BUTTON}>
          Cancel
        </button>
      </div>
    </CheckInForm>
  );
}
