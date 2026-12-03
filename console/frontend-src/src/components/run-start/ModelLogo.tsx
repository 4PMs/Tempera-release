import { cn } from "@/lib/utils";

type Logo = { match: RegExp; src: string; /** A black logo that has to turn white on a dark ground. */ invertOnDark?: boolean };

const LOGOS: Logo[] = [
  { match: /^(gpt|chatgpt|codex|o[134](-|$))|openai/i, src: "/model-logos/openai.png", invertOnDark: true },
  { match: /deepseek/i, src: "/model-logos/deepseek.png" },
];

/** The logo of a well-known model's maker, found from the model name and then from its provider; undefined for the ones we have none for. */
export function logoFor(model?: string | null, provider?: string | null): Logo | undefined {
  return LOGOS.find((logo) => (model ? logo.match.test(model) : false)) ?? LOGOS.find((logo) => (provider ? logo.match.test(provider) : false));
}

/** The maker's logo beside a model, or nothing when the model is not a well-known one. */
export function ModelLogo({ model, provider, className }: { model?: string | null; provider?: string | null; className?: string }) {
  const logo = logoFor(model, provider);
  if (!logo) return null;
  return <img src={logo.src} alt="" draggable={false} className={cn("size-4 shrink-0 object-contain", logo.invertOnDark && "dark:invert", className)} />;
}
