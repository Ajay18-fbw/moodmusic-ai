import { useMutation } from "@tanstack/react-query";
import { useLocation } from "react-router";

import { FormError } from "./FormParts";
import { signOut, useSession } from "./session";
import { SignInLinks } from "./SignInLinks";

export function AccountSection() {
  const session = useSession();
  const location = useLocation();
  const leaving = useMutation({ mutationFn: signOut });

  return (
    <section aria-labelledby="account-heading" className="flex flex-col items-start gap-3 rounded-2xl border border-line bg-surface p-5">
      <h2 id="account-heading" className="font-display text-xl font-semibold">
        Account
      </h2>
      {session.status === "restoring" && <p className="text-fg-muted">Checking who is signed in…</p>}
      {session.status === "signed-out" && (
        <>
          <p className="text-fg-muted">You are not signed in.</p>
          <SignInLinks from={location} />
        </>
      )}
      {session.status === "signed-in" && (
        <>
          <p className="max-w-full break-words">
            Signed in as <span className="font-medium">{session.user.email}</span>
          </p>
          <button
            type="button"
            onClick={() => leaving.mutate()}
            className="min-h-11 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised"
          >
            Sign out
          </button>
          <FormError>{leaving.isError && "Signing out did not work, so you are still signed in. Try again."}</FormError>
        </>
      )}
    </section>
  );
}
