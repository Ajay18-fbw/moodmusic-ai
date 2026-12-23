import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { useDocumentTitle } from "../songs/useDocumentTitle";
import { fieldErrors, FormError, formMessage, PasswordField, SubmitButton, TextField } from "./FormParts";
import { useReturnTo } from "./returnTo";
import { register, useSession } from "./session";

const MIN_PASSWORD_LENGTH = 12; // API_SPECIFICATION.md section 2.2

export function SignUpPage() {
  useDocumentTitle("Create an account");
  const session = useSession();
  const { state: linkState } = useLocation();
  const returnTo = useReturnTo();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [isAdult, setIsAdult] = useState(false);
  const attempt = useMutation({
    mutationFn: () =>
      register({
        email: email.trim(),
        password,
        display_name: displayName.trim() || null,
        age_confirmed: isAdult,
      }),
  });
  const errors = fieldErrors(attempt.error);

  if (session.status === "signed-in") return <Navigate to={returnTo} state={returnTo.state} replace />;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!attempt.isPending) attempt.mutate();
  }

  return (
    <div className="flex max-w-md flex-col gap-8">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Create an account</h1>
        <p className="text-fg-muted">
          With an account you can say how a song feels. Others see only the totals, never who rated.
        </p>
      </header>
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
          autoComplete="new-password"
          required
          minLength={MIN_PASSWORD_LENGTH}
          maxLength={128}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          error={errors.password}
          hint={`At least ${MIN_PASSWORD_LENGTH} characters. A few random words work well. Keep it safe: a forgotten password cannot be reset yet.`}
        />
        <TextField
          label="Name (optional)"
          name="name"
          autoComplete="nickname"
          maxLength={50}
          value={displayName}
          onChange={(event) => setDisplayName(event.target.value)}
          error={errors.display_name}
          hint="Only you see it."
        />
        <label className="flex min-h-11 items-center gap-3">
          <input
            type="checkbox"
            required
            checked={isAdult}
            onChange={(event) => setIsAdult(event.target.checked)}
            className="size-5 shrink-0 accent-ember"
          />
          I am 18 or older
        </label>
        <FormError>{attempt.isError && formMessage(attempt.error)}</FormError>
        <SubmitButton isBusy={attempt.isPending}>Create account</SubmitButton>
      </form>
      <p className="text-fg-muted">
        Already have an account?{" "}
        <Link to="/sign-in" state={linkState} className="text-tide underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
