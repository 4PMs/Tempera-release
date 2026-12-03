import { Database, Folder, Globe, Hash, Link2, Network, Server } from "lucide-react";
import { t } from "@/i18n";
import type { GroupId } from "./groups.ts";

export const GROUP_ICON = { ip: Network, url: Link2, identifier: Hash, web: Globe, server: Server, database: Database, files: Folder, network: Network } as const;

export function groupLabel(id: GroupId): string {
  switch (id) {
    case "ip": return t("IP 주소");
    case "url": return t("URL");
    case "identifier": return t("기타 식별 자산");
    case "web": return t("웹·애플리케이션");
    case "server": return t("서버");
    case "database": return t("데이터베이스");
    case "files": return t("파일·저장소");
    case "network": return t("네트워크");
  }
}

/** One soft tint for each group, as a plate on the floor of the scene: hue says which group, the lightness keeps the icons and names readable. */
const HUE: Record<GroupId, { hue: number; chroma: number }> = { ip: { hue: 245, chroma: 0.055 }, url: { hue: 175, chroma: 0.05 }, identifier: { hue: 40, chroma: 0.04 }, network: { hue: 250, chroma: 0.008 }, web: { hue: 250, chroma: 0.026 }, server: { hue: 300, chroma: 0.024 }, database: { hue: 170, chroma: 0.028 }, files: { hue: 85, chroma: 0.03 } };
export function groupTint(id: GroupId, dark: boolean): { fill: string; edge: string } {
  const { hue, chroma } = HUE[id];
  return dark
    ? { fill: `oklch(0.27 ${chroma * 0.6} ${hue})`, edge: `oklch(0.37 ${chroma * 0.6} ${hue})` }
    : { fill: `oklch(0.955 ${chroma} ${hue})`, edge: `oklch(0.87 ${chroma * 1.3} ${hue})` };
}
