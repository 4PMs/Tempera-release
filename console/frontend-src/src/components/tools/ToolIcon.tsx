import { Globe, Radar, ShieldAlert, SquareTerminal, Wrench, Code2, type LucideIcon } from "@/components/ui/icons";
import { siCurl, siGnubash, siPython } from "simple-icons";
import { nmapPath } from "./nmapMark";

type SvgBrand = { path: string; hex: string; title: string; box?: number };
type ImgBrand = { img: string; title: string };
type Brand = SvgBrand | ImgBrand;

const BRAND: Record<string, Brand> = {
  python3: siPython, python: siPython, curl: siCurl, bash: siGnubash,
  nmap:    { path: nmapPath, hex: "1F5F8B", title: "Nmap", box: 512 },
  ffuf:    { img: "/tool-logos/ffuf.png",    title: "ffuf" },
  sqlmap:  { img: "/tool-logos/sqlmap.png",  title: "sqlmap" },
  nuclei:  { img: "/tool-logos/nuclei.png",  title: "nuclei" },
  hydra:      { img: "/tool-logos/hydra.png",      title: "hydra" },
  msfconsole: { img: "/tool-logos/msfconsole.png", title: "Metasploit" },
  jq:         { img: "/tool-logos/jq.png",         title: "jq" },
};

const BY_CATEGORY: Record<string, LucideIcon> = { recon: Radar, http: Globe, shell: SquareTerminal, scripting: Code2, kali: ShieldAlert };
const BY_KIND: Record<string, LucideIcon> = { http: Globe, script: Code2, command: SquareTerminal };

/** The tool's mark on a white tile, as the marketplace cards have it: the vendor logo where there is one, otherwise a symbol for its category or kind. */
export function ToolIcon({ name, category, kind, size = 48 }: { name: string; category?: string; kind?: string; size?: number }) {
  const brand = BRAND[name.toLowerCase()];
  const Fallback = (category && BY_CATEGORY[category]) || (kind && BY_KIND[kind]) || Wrench;
  const imgSize = Math.round(size * 0.72);
  return (
    <span className="inline-flex shrink-0 items-center justify-center rounded-lg border border-black/10 bg-white shadow-sm" style={{ width: size, height: size }} aria-hidden>
      {brand && "img" in brand
        ? <img src={(brand as ImgBrand).img} alt={(brand as ImgBrand).title} width={imgSize} height={imgSize} style={{ objectFit: "contain" }} />
        : brand
          ? <svg viewBox={`0 0 ${(brand as SvgBrand).box ?? 24} ${(brand as SvgBrand).box ?? 24}`} width={size * 0.58} height={size * 0.58} fill={`#${(brand as SvgBrand).hex}`}><path d={(brand as SvgBrand).path} /></svg>
          : <Fallback size={size * 0.52} color="#3f4752" strokeWidth={0} />}
    </span>
  );
}
