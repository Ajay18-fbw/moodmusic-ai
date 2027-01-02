import type { ReactNode } from "react";

export function External({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="text-tide underline">
      {children}
    </a>
  );
}

/** Must be next to every button that loads YouTube's player. */
export function YouTubeNotice({ children }: { children: ReactNode }) {
  return (
    <p className="max-w-prose text-sm text-fg-muted">
      This loads YouTube&rsquo;s own player, which can show ads. YouTube then sees your IP address. The{" "}
      <External href="https://www.youtube.com/t/terms">YouTube Terms of Service</External> and{" "}
      <External href="https://policies.google.com/privacy">Google Privacy Policy</External> apply. {children}
    </p>
  );
}
