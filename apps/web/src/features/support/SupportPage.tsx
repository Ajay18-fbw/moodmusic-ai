import { useDocumentTitle } from "../songs/useDocumentTitle";
import { SUPPORT_RESOURCES } from "./resources";

export function SupportPage() {
  useDocumentTitle("Support");
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Support</h1>
        <p className="text-fg-muted">
          MoodMusic is a music app and cannot give medical or psychological help. These services can, and you do not need
          a special reason to contact them.
        </p>
      </header>
      <ul className="flex flex-col gap-4">
        {SUPPORT_RESOURCES.map(({ region, name, detail, link }) => (
          <li key={region} className="flex flex-col items-start gap-2 rounded-2xl border border-line bg-surface p-5">
            <h2 className="font-display text-xl font-semibold">{region}</h2>
            <p>
              <span className="font-medium">{name}.</span> {detail}
            </p>
            <a href={link.href} rel="noreferrer" className="flex min-h-11 items-center text-tide underline">
              {link.label}
            </a>
          </li>
        ))}
      </ul>
      <p>If you or someone else is in danger right now, call your local emergency number.</p>
    </div>
  );
}
