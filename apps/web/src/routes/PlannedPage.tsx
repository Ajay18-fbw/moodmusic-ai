import type { ReactNode } from "react";

import { sectionByPath } from "../app/sections";

/** An honest placeholder: what the page will do and which milestone delivers it. */
export function PlannedPage({ path, children }: { path: string; children?: ReactNode }) {
  const section = sectionByPath(path);
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">{section.label}</h1>
        <p className="max-w-prose text-fg-muted">{section.summary}</p>
      </header>
      <p className="w-fit rounded-full border border-line bg-surface px-3 py-1 font-mono text-xs text-fg-muted">
        Not built yet · arrives in milestone {section.milestone}
      </p>
      {children}
    </div>
  );
}
