import { useEffect, useState } from "react";

export const isDark = () => document.documentElement.classList.contains("dark");

/** The WebGL canvas cannot read `var(--x)` or oklch(): this resolves a token to the rgb the browser paints, with an optional alpha. */
export function resolveColor(value: string, alpha = 1): string {
  const named = /^var\((--[\w-]+)\)$/.exec(value);
  const raw = named ? getComputedStyle(document.documentElement).getPropertyValue(named[1]!).trim() : value;
  const pixel = document.createElement("canvas");
  pixel.width = pixel.height = 1;
  const ctx = pixel.getContext("2d", { willReadFrequently: true });
  if (!ctx) return raw;
  ctx.fillStyle = "#000";
  ctx.fillStyle = raw;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b, a = 255] = ctx.getImageData(0, 0, 1, 1).data;
  // A token with its own alpha (the dark border is white at 10%) keeps it: read back as opaque it would paint a bright white line.
  const opacity = Math.round(alpha * (a / 255) * 1000) / 1000;
  return opacity >= 1 ? `rgb(${r}, ${g}, ${b})` : `rgba(${r}, ${g}, ${b}, ${opacity})`;
}

/** One rule for every label on a graph canvas: to the right of its node, with a halo in the surface colour so a line under it does not cut the letters. */
export function drawLabel(ctx: CanvasRenderingContext2D, data: { x: number; y: number; size: number; label?: string | null }, settings: { labelSize: number; labelFont: string; labelWeight: string }, colours: { label: string; halo: string }) {
  if (!data.label) return;
  ctx.font = `${settings.labelWeight} ${settings.labelSize}px ${settings.labelFont}`;
  const x = data.x + data.size + 5;
  const y = data.y + settings.labelSize / 3;
  ctx.lineJoin = "round";
  ctx.lineWidth = 4;
  ctx.strokeStyle = colours.halo;
  ctx.strokeText(data.label, x, y);
  ctx.fillStyle = colours.label;
  ctx.fillText(data.label, x, y);
}

/** Re-read when the theme flips: a canvas holds resolved colours, not variables. */
export function useDark(): boolean {
  const [dark, setDark] = useState(isDark);
  useEffect(() => {
    const observer = new MutationObserver(() => setDark(isDark()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  return dark;
}
