import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { ApiError } from "../../api/client";
import { formatDate } from "../songs/format";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { fieldErrors, FormError, formMessage, PasswordField, SubmitButton, TextField } from "./FormParts";
import { useReturnTo } from "./returnTo";
import { keepAccount, signIn, useSession } from "./session";

export function SignInPage() {
  useDocumentTitle("Sign in");
  const session = useSession();
  const { state: linkState } = useLocation();
  const returnTo = useReturnTo();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const attempt = useMutation({ mutationFn: () => signIn(email.trim(), password) });
  const keeping = useMutation({ mutationFn: () => keepAccount(email.trim(), password) });
  const error = keeping.error ?? attempt.error;
  const errors = fieldErrors(error);
  const deletionDate = keeping.isError ? null : pendingDeletionDate(attempt.error);

  if (session.status === "signed-in") return <Navigate to={returnTo} state={returnTo.state} replace />;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (attempt.isPending || keeping.isPending) return;
    keeping.reset();
    attempt.mutate();
  }

  return (
    <div className="flex max-w-md flex-col gap-8">
      <h1 className="font-display text-4xl font-semibold tracking-tight">Sign in</h1>
      <form onSubmit={submit} className="flex flex-col gap-5">
        <TextField
          label="Email"
          type="email"
          name="email"
          autoComplete="username"
          required
          maxLength={254}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          error={errors.email}
        />
        <PasswordField
          label="Password"
          name="password"
          autoComplete="current-password"
          required
          maxLength={128}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          error={errors.password}
        />
        <FormError>
          {error && !deletionDate && formMessage(error)}
          {deletionDate && (
            <div className="flex flex-col items-start gap-3 rounded-xl border border-line bg-surface p-4 text-base text-fg">
              <p>
                You asked to delete this account. Everything in it will be deleted after{" "}
                {formatDate(deletionDate)}.
              </p>
              <button
                type="button"
                aria-disabled={keeping.isPending}
                onClick={() => !keeping.isPending && keeping.mutate()}
                className="min-h-11 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised aria-disabled:opacity-60"
              >
                Keep my account and sign in
              </button>
            </div>
          )}
        </FormError>
        <SubmitButton isBusy={attempt.isPending}>Sign in</SubmitButton>
      </form>
      <p className="text-fg-muted">
        New here?{" "}
        <Link to="/sign-up" state={linkState} className="text-tide underline">
          Create an account
        </Link>
      </p>
    </div>
  );
}

/** When the password was right, but the account is waiting for its deletion. */
function pendingDeletionDate(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const date = error.problem?.grace_period_ends;
  return typeof date === "string" ? date : null;
}
