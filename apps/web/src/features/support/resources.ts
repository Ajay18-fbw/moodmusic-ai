export interface SupportResource {
  region: string;
  name: string;
  detail: string;
  link: { href: string; label: string };
}

/**
 * Where the support page points to. Add a region here.
 * Checked on 2026-12-31 against pib.gov.in (Tele-MANAS) and findahelpline.com/about.
 */
export const SUPPORT_RESOURCES: readonly SupportResource[] = [
  {
    region: "India",
    name: "Tele-MANAS",
    detail: "The Indian government's mental health helpline. Free, day and night, in 20 languages.",
    link: { href: "tel:14416", label: "Call 14416" },
  },
  {
    region: "Every other country",
    name: "Find A Helpline",
    detail: "A free directory of helplines in more than 175 countries, by phone, text or chat.",
    link: { href: "https://findahelpline.com", label: "Open findahelpline.com" },
  },
];
