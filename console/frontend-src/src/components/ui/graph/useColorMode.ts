import { useEffect, useState } from "react";

/** "dark" or "light" by <html>'s class, kept current when the theme switches (React Flow styles itself from this). */
export function useColorMode(): "dark" | "light" {
  const read = () => (document.documentElement.classList.contains("dark") ? "dark" : "light");
  const [mode, setMode] = useState<"dark" | "light">(read);
  useEffect(() => {
    const observer = new MutationObserver(() => setMode(read()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  return mode;
}
