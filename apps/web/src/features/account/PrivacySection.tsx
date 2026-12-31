import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { type AccountExport, apiPost } from "../../api/client";
import { formatDate } from "../songs/format";
import { fieldErrors, FormError, formMessage, PasswordField } from "./FormParts";
import { PrivacyChoices } from "./PrivacyChoices";
import { deleteAccount, useSession } from "./session";

const QUIET_BUTTON =
  "min-h-11 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised aria-disabled:opacity-60";

/** Stays on the page after a deletion, to say what happens next. */
export function PrivacySection() {
  const session = useSession();
  const [deletedAfter, setDeletedAfter] = useState<string | null>(null);

  if (session.status !== "signed-in" && deletedAfter === null) return null;
  return (
    <section
      aria-labelledby="privacy-heading"
      className="flex flex-col gap-6 rounded-2xl border border-line bg-surface p-5"
    >
      <h2 id="privacy-heading" className="font-display text-xl font-semibold">
        Privacy & data
      </h2>
      {session.status === "signed-in" ? (
        <>
          <PrivacyChoices />
          <DownloadData />
          <DeleteAccount onDeleted={setDeletedAfter} />
        </>
      ) : (
        <p tabIndex={-1} ref={takeFocus} className="max-w-prose outline-none">
          Your account is closed, and you are signed out everywhere. Everything in it will be deleted after{" "}
          {deletedAfter && formatDate(deletedAfter)}. To keep it, sign in before then with the same email and
          password.
        </p>
      )}
    </section>
  );
}

/** For a part that replaces the one that had the focus. */
function takeFocus(element: HTMLElement | null) {
  element?.focus();
}

function DownloadData() {
  const download = useMutation({
    mutationFn: async () => saveFile(await apiPost<AccountExport>("/me/export")),
  });
  return (
    <div className="flex flex-col items-start gap-3">
      <h3 className="font-medium">Download my data</h3>
      <p className="max-w-prose text-fg-muted">
        One file (JSON) with your profile, your privacy choices, your song ratings, your likes, saved tracks and playlists, your listening history, your mood check-ins, your sign-ins and your account&apos;s security events.
      </p>
      <button
        type="button"
        aria-disabled={download.isPending}
        onClick={() => !download.isPending && download.mutate()}
        className={QUIET_BUTTON}
      >
        Download
      </button>
      <p role="status" className="text-sm text-fg-muted empty:hidden">
        {download.isSuccess && "Your file is in your browser's downloads."}
      </p>
      <FormError>{download.isError && formMessage(download.error)}</FormError>
    </div>
  );
}

function saveFile(data: AccountExport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `moodmusic-data-${data.exported_at.slice(0, 10)}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

function DeleteAccount({ onDeleted }: { onDeleted: (deletedAfter: string) => void }) {
  const [isOpen, setIsOpen] = useState<boolean | null>(null); // null: not opened yet
  const [password, setPassword] = useState("");
  const deletion = useMutation({ mutationFn: () => deleteAccount(password), onSuccess: onDeleted });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!deletion.isPending) deletion.mutate();
  }

  function close() {
    setIsOpen(false);
    setPassword("");
    deletion.reset();
  }

  return (
    <div className="flex flex-col items-start gap-3">
      <h3 className="font-medium">Delete my account</h3>
      <p className="max-w-prose text-fg-muted">
        This closes your account at once and signs you out everywhere. After 7 days, your profile, ratings, library, history,
        check-ins and sign-ins are deleted for good. Until then you can sign in to keep your account.
      </p>
      {isOpen ? (
        <form
          aria-label="Confirm the deletion"
          tabIndex={-1}
          ref={takeFocus}
          onSubmit={submit}
          className="flex w-full max-w-md flex-col gap-4 outline-none"
        >
          <PasswordField
            label="Your password, to confirm"
            name="password"
            autoComplete="current-password"
            required
            maxLength={128}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            error={fieldErrors(deletion.error).password}
          />
          <FormError>{deletion.isError && formMessage(deletion.error)}</FormError>
          <div className="flex flex-wrap gap-3">
            <button
              type="submit"
              aria-disabled={deletion.isPending}
              className="min-h-11 rounded-xl border border-ember px-4 font-medium text-ember transition-colors hover:bg-raised aria-disabled:opacity-60"
            >
              Delete my account
            </button>
            <button type="button" onClick={close} className={QUIET_BUTTON}>
              Keep it
            </button>
          </div>
        </form>
      ) : (
        <button
          type="button"
          ref={isOpen === false ? takeFocus : null}
          onClick={() => setIsOpen(true)}
          className={QUIET_BUTTON}
        >
          Delete account…
        </button>
      )}
    </div>
  );
}
