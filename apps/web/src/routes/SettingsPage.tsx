import { useApiVersion } from "../api/status";
import { PlannedPage } from "./PlannedPage";

function ApiStatus() {
  const version = useApiVersion();

  if (version.isPending) return <p className="text-fg-muted">Checking the API…</p>;
  if (version.isError) {
    return (
      <p className="text-fg-muted">
        The API is not reachable. Start it with{" "}
        <code className="font-mono text-tide">uv run uvicorn moodmusic_api.main:create_app --factory</code>.
      </p>
    );
  }
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1 font-mono text-sm">
      <dt className="text-fg-muted">API</dt>
      <dd>connected ({version.data.api})</dd>
      <dt className="text-fg-muted">Version</dt>
      <dd>{version.data.version}</dd>
      <dt className="text-fg-muted">Build</dt>
      <dd>{version.data.git_sha}</dd>
    </dl>
  );
}

export function SettingsPage() {
  return (
    <PlannedPage path="/settings">
      <section aria-labelledby="build-heading" className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
        <h2 id="build-heading" className="font-display text-xl font-semibold">
          About this build
        </h2>
        <ApiStatus />
      </section>
    </PlannedPage>
  );
}
