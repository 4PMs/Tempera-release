/** A name for the environment taken from its address, so the person does not start from a blank field: the host, with the port when there is one. */
export function suggestName(address: string): string {
  const text = address.trim();
  if (!text || /\s/.test(text)) return "";
  try {
    const url = new URL(text.includes("://") ? text : `http://${text}`);
    const host = url.hostname.replace(/^www\./, "");
    if (!host) return "";
    return (url.port ? `${host}-${url.port}` : host).slice(0, 64);
  } catch {
    return "";
  }
}
