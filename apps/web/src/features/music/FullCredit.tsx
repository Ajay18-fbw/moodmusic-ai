import type { Attribution } from "../../api/client";

export function FullCredit({ attribution }: { attribution: Attribution }) {
  const { license, provider, source_page_url, text } = attribution;
  return (
    <section aria-labelledby="credit-heading" className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-5">
      <h2 id="credit-heading" className="font-display text-xl font-semibold">
        Credit and licence
      </h2>
      <p className="break-words">{text}</p>
      <p className="flex flex-wrap gap-x-6 text-sm">
        <a
          href={source_page_url}
          target="_blank"
          rel="noopener noreferrer"
          className="flex min-h-11 items-center text-tide underline"
        >
          See it on {provider}
        </a>
        <a
          href={license.url}
          target="_blank"
          rel="noopener noreferrer license"
          className="flex min-h-11 items-center text-tide underline"
        >
          Read the {license.label} licence
        </a>
      </p>
    </section>
  );
}
