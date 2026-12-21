import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="font-display text-4xl font-semibold tracking-tight">Page not found</h1>
      <p className="text-fg-muted">There is nothing at this address.</p>
      <Link to="/" className="w-fit rounded-xl bg-ember px-4 py-2.5 font-medium text-ink">
        Go to Home
      </Link>
    </div>
  );
}
