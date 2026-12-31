import { ConsentChoice, useConsents } from "./ConsentChoice";
import { CONSENTS } from "./consents";

export function PrivacyChoices() {
  const current = useConsents();
  return (
    <div className="flex flex-col gap-4">
      <h3 className="font-medium">Privacy choices</h3>
      {current.isPending && <p className="text-fg-muted">Loading your choices…</p>}
      {current.isError && (
        <p className="text-fg-muted">Your choices could not be loaded. Reload the page to try again.</p>
      )}
      {current.isSuccess &&
        CONSENTS.map(({ purpose }) => <ConsentChoice key={purpose} purpose={purpose} answers={current.data} />)}
      <p className="text-sm text-fg-muted">
        Patterns and suggestions are not built yet. Your choices about them count from the day they arrive.
      </p>
    </div>
  );
}
