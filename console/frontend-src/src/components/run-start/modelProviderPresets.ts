/**
 * Known OpenAI-compatible endpoints, so adding a provider starts from a name and an address that are already right (the way Open WebUI's connection
 * dialog suggests the usual base URLs). Choosing one fills the id, the name and the address; all three can still be changed.
 */
export type ProviderPreset = { id: string; label: string; baseUrl: string };

export const PROVIDER_PRESETS: ProviderPreset[] = [
  { id: "openrouter", label: "OpenRouter", baseUrl: "https://openrouter.ai/api/v1" },
  { id: "openai", label: "OpenAI", baseUrl: "https://api.openai.com/v1" },
  { id: "groq", label: "Groq", baseUrl: "https://api.groq.com/openai/v1" },
  { id: "mistral", label: "Mistral", baseUrl: "https://api.mistral.ai/v1" },
  { id: "xai", label: "xAI", baseUrl: "https://api.x.ai/v1" },
  { id: "gemini", label: "Google Gemini", baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai" },
  { id: "ollama", label: "Ollama (로컬)", baseUrl: "http://localhost:11434/v1" },
];

const ID_PATTERN = /^[a-z0-9][a-z0-9_-]{0,31}$/;

/** A provider id the server accepts, made from a name or an address host; "" when nothing usable can be made. */
export function providerIdFrom(text: string): string {
  const slug = text.toLowerCase().replace(/^https?:\/\//, "").replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 32).replace(/-+$/, "");
  return ID_PATTERN.test(slug) ? slug : "";
}

/** Why a base URL cannot be used, or "" when it can: an http(s) address without spaces. */
export function baseUrlProblem(value: string): string {
  const text = value.trim();
  if (!text) return "";
  try {
    const url = new URL(text);
    if (url.protocol !== "http:" && url.protocol !== "https:") return "scheme";
    return /\s/.test(text) ? "scheme" : "";
  } catch {
    return "scheme";
  }
}
