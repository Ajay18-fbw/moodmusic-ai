import type { ConsentChoices } from "../../api/client";

export type ConsentPurpose = keyof ConsentChoices;

/** A change of meaning here needs a new POLICY_VERSION in the API. */
export const CONSENTS: readonly { purpose: ConsentPurpose; label: string; explanation: string }[] = [
  {
    purpose: "mood_tracking",
    label: "Save my mood check-ins",
    explanation:
      "Keeps your check-ins so you can look back at them. When this is off, a check-in is used once and then forgotten. If you turn it off later, saved check-ins are deleted after 30 days.",
  },
  {
    purpose: "wellbeing_insights",
    label: "Show me patterns in my mood and listening",
    explanation:
      "Compares your saved check-ins with what you play, for your eyes only. The results are not stored. Turning it off stops this at once.",
  },
  {
    purpose: "product_analytics",
    label: "Help improve MoodMusic",
    explanation:
      "Uses your listening and ratings, without your name or email, to check how good our suggestions are. Turning it off leaves you out from then on.",
  },
];

export const ALL_OFF: ConsentChoices = {
  mood_tracking: false,
  wellbeing_insights: false,
  product_analytics: false,
};
