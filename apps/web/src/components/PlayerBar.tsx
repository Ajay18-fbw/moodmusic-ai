/**
 * Persistent player area. In M0 it only reserves its place in the layout: there are no
 * fake controls. Real playback (HTMLAudioElement + Media Session) arrives in M1.
 */
export function PlayerBar() {
  return (
    <section
      aria-label="Player"
      className="fixed inset-x-0 bottom-14 z-20 border-t border-line bg-raised/95 backdrop-blur lg:bottom-0 lg:left-60"
    >
      <div className="mx-auto flex max-w-5xl items-center gap-4 px-4 py-3 sm:px-6 lg:px-10">
        <div aria-hidden="true" className="size-10 shrink-0 rounded-lg border border-line bg-surface" />
        <div className="min-w-0">
          <p className="text-sm font-medium text-fg">Nothing playing</p>
          <p className="text-xs text-fg-muted">Playback arrives in milestone M1.</p>
        </div>
      </div>
    </section>
  );
}
