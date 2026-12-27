import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, Navigate, useLocation } from "react-router";

import { useDocumentTitle } from "../songs/useDocumentTitle";
import { fieldErrors, FormError, formMessage, PasswordField, SubmitButton, TextField } from "./FormParts";
import { useReturnTo } from "./returnTo";
import { signIn, useSession } from "./session";

export function SignInPage() {
  useDocumentTitle("Sign in");
  const session = useSession();
  const { state: linkState } = useLocation();
  const returnTo = useReturnTo();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const attempt = useMutation({ mutationFn: () => signIn(email.trim(), password) });
  const errors = fieldErrors(attempt.error);

  if (session.status === "signed-in") return <Navigate to={returnTo} state={returnTo.state} replace />;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!attempt.isPending) attempt.mutate();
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
        <FormError>{attempt.isError && formMessage(attempt.error)}</FormError>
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
