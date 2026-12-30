import { useApiVersion } from "../api/status";
import { sectionByPath } from "../app/sections";
import { AccountSection } from "../features/account/AccountSection";
import { PrivacySection } from "../features/account/PrivacySection";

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
  const section = sectionByPath("/settings");
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">{section.label}</h1>
        <p className="max-w-prose text-fg-muted">{section.summary}</p>
      </header>
      <AccountSection />
      <PrivacySection />
      <section aria-labelledby="build-heading" className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
        <h2 id="build-heading" className="font-display text-xl font-semibold">
          About this build
        </h2>
        <ApiStatus />
      </section>
    </div>
  );
}
