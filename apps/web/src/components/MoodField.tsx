/**
 * The Mood Field: the product's signature visual (PRD.md section 12.1).
 * Pleasantness (valence) runs left to right, energy (arousal) bottom to top. Colour only
 * hints at the region; the axis labels carry the meaning. Ambient motion stops under
 * prefers-reduced-motion.
 */
export function MoodField({ className = "" }: { className?: string }) {
  return (
    <div
      role="img"
      aria-label="Mood Field: pleasantness increases from left to right and energy from bottom to top."
      className={`relative isolate aspect-[4/3] overflow-hidden rounded-3xl border border-line bg-surface ${className}`}
    >
      <MoodFieldArt />
    </div>
  );
}

/** Fills its positioned parent. Purely visual. */
export function MoodFieldArt() {
  return (
    <>
      <div aria-hidden="true" className="absolute inset-[-15%] motion-safe:animate-drift">
        <div className="absolute top-0 right-0 size-3/5 rounded-full bg-mood-amber/45 blur-3xl" />
        <div className="absolute top-0 left-0 size-3/5 rounded-full bg-mood-rose/40 blur-3xl" />
        <div className="absolute bottom-0 left-0 size-3/5 rounded-full bg-mood-indigo/55 blur-3xl" />
        <div className="absolute right-0 bottom-0 size-3/5 rounded-full bg-mood-teal/45 blur-3xl" />
      </div>

      <div aria-hidden="true" className="absolute inset-0">
        <div className="absolute inset-y-6 left-1/2 w-px bg-fg/15" />
        <div className="absolute inset-x-6 top-1/2 h-px bg-fg/15" />
      </div>

      <div aria-hidden="true" className="pointer-events-none absolute inset-0 font-mono text-[0.68rem] tracking-wide text-fg uppercase">
        <span className="absolute top-3 left-1/2 -translate-x-1/2 rounded-full bg-ink/70 px-2 py-0.5">
          More energy
        </span>
        <span className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-ink/70 px-2 py-0.5">
          Calmer
        </span>
        <span className="absolute top-1/2 left-3 -translate-y-1/2 rounded-full bg-ink/70 px-2 py-0.5">
          Less pleasant
        </span>
        <span className="absolute top-1/2 right-3 -translate-y-1/2 rounded-full bg-ink/70 px-2 py-0.5">
          More pleasant
        </span>
      </div>
    </>
  );
}
