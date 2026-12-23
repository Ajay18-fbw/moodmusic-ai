import { Icon } from "../../components/Icon";

/** Album art. Decorative: the title is always written next to it. */
export function Artwork({ url, className }: { url: string | null; className: string }) {
  const box = `shrink-0 overflow-hidden rounded-lg border border-line bg-surface ${className}`;
  if (!url) {
    return (
      <span aria-hidden="true" className={`${box} grid place-items-center text-fg-muted`}>
        <Icon name="note" />
      </span>
    );
  }
  return <img src={url} alt="" loading="lazy" referrerPolicy="no-referrer" className={`${box} object-cover`} />;
}
