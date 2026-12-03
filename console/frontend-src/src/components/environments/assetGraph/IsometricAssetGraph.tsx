import { useEffect, useMemo, useRef, useState } from "react";
import { t } from "@/i18n";
import { useDark, resolveColor } from "../../../lib/graphCanvas.ts";
import { isometricModel } from "./isometric.ts";
import type { TopologyAsset, TopologyLink } from "./topology.ts";

let rendererImport: Promise<{ mountFossflow: (host: HTMLElement, props: import("fossflow").IsoflowProps) => { destroy: () => void } }> | undefined;
export function preloadIsometricRenderer() {
  return rendererImport ??= import(/* @vite-ignore */ `${import.meta.env.BASE_URL}fossflow-renderer.js`).catch((error) => { rendererImport = undefined; throw error; });
}

export function IsometricAssetGraph({ assets, links }: { assets: TopologyAsset[]; links: TopologyLink[] }) {
  const host = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const model = useMemo(() => isometricModel(assets, links), [assets, links]);
  const dark = useDark();
  useEffect(() => {
    if (!host.current || !assets.length) return;
    let disposed = false;
    let renderer: { destroy: () => void } | undefined;
    setStatus("loading");
    preloadIsometricRenderer().then((module) => {
      if (disposed || !host.current) return;
      renderer = module.mountFossflow(host.current, { initialData: model, editorMode: "EXPLORABLE_READONLY", mainMenuOptions: [], width: "100%", height: "100%", renderer: { showGrid: true, backgroundColor: resolveColor("var(--background)") } });
      setStatus("ready");
    }).catch(() => { if (!disposed) setStatus("error"); });
    return () => { disposed = true; renderer?.destroy(); };
  }, [model, dark, assets.length]);
  if (!assets.length) return <div className="grid h-full min-h-[480px] place-items-center text-sm text-muted-foreground">{t("등록된 자산 없음")}</div>;
  return <div className="iso-host relative h-full min-h-[480px] w-full" role="region" aria-label={t("자산 그래프")}>
    {/* The renderer draws connector arrowheads in black with a white outline and a card that names the view twice; both are set to the page's quiet tones. */}
    <style>{`
      .iso-host polygon[fill="black"] { fill: #8b93a7; stroke: none; transform: scale(.55); transform-box: fill-box; transform-origin: center; }
      .iso-host .MuiCard-root:not(:has(button)) { display: none; }
    `}</style>
    <div ref={host} className="absolute inset-0" style={{ color: "#27324b", colorScheme: "light", fontFamily: "Pretendard, system-ui, sans-serif" }} />
    {status !== "ready" && <div className="absolute inset-0 grid place-items-center bg-background text-sm text-muted-foreground" role={status === "error" ? "alert" : "status"}>{t(status === "error" ? "자산 그래프를 불러오지 못했습니다." : "불러오는 중")}</div>}
  </div>;
}
