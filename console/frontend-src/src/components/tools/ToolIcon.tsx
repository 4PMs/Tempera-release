import { Globe, Radar, SquareTerminal, Wrench, Code2, type LucideIcon } from "@/components/ui/icons";
import { siCurl, siGnubash, siPython } from "simple-icons";
import { nmapPath } from "./nmapMark";

const BRAND: Record<string, { path: string; hex: string; title: string; box?: number }> = {
  python3: siPython, python: siPython, curl: siCurl, bash: siGnubash,
  nmap: { path: nmapPath, hex: "1F5F8B", title: "Nmap", box: 512 },
};
const BY_CATEGORY: Record<string, LucideIcon> = { recon: Radar, http: Globe, shell: SquareTerminal, scripting: Code2 };
const BY_KIND: Record<string, LucideIcon> = { http: Globe, script: Code2, command: SquareTerminal };

/** The tool's mark on a white tile, as the marketplace cards have it: the vendor logo where there is one, otherwise a symbol for its category or kind. */
export function ToolIcon({ name, category, kind, size = 48 }: { name: string; category?: string; kind?: string; size?: number }) {
  const brand = BRAND[name.toLowerCase()];
  const Fallback = (category && BY_CATEGORY[category]) || (kind && BY_KIND[kind]) || Wrench;
  return (
    <span className="inline-flex shrink-0 items-center justify-center rounded-lg border border-black/10 bg-white shadow-sm" style={{ width: size, height: size }} aria-hidden>
      {brand
        ? <svg viewBox={`0 0 ${brand.box ?? 24} ${brand.box ?? 24}`} width={size * 0.58} height={size * 0.58} fill={`#${brand.hex}`}><path d={brand.path} /></svg>
        : <Fallback size={size * 0.52} color="#3f4752" strokeWidth={0} />}
    </span>
  );
}
