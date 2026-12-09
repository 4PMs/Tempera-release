import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";

// Side by side needs room for two panels with a real minimum width each, not just a wide window: the sidebar
// beside this frame can take 200px (expanded) or 48px (collapsed) out of the same viewport, so the choice has
// to follow this frame's own width, not window.innerWidth, or collapsing/expanding the sidebar can leave the
// layout stuck in the wrong mode, or wedge the split into less room than it needs.
const SPLIT_MIN_WIDTH = 720;

/** The same split Run monitor for every execution adapter. */
export function RunMonitorFrame({ header, summary, feed, side }: { header: ReactNode; /** A row under the header, outside the split, for what the Run is doing at a glance. */ summary?: ReactNode; feed: ReactNode; side: ReactNode }) {
  const frame = useRef<HTMLElement>(null);
  const [wide, setWide] = useState(false);
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return undefined;
    const measure = () => setWide(element.clientWidth >= SPLIT_MIN_WIDTH);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return <main ref={frame} className="flex min-h-0 flex-1 flex-col overflow-hidden bg-card">
    <header className="flex h-12 shrink-0 items-center gap-2.5 border-b border-border px-4">{header}</header>
    {summary}
    {wide ? <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
      <ResizablePanel defaultSize="50%" minSize="30%">{feed}</ResizablePanel>
      <ResizableHandle />
      <ResizablePanel defaultSize="50%" minSize="30%"><div className="flex h-full min-h-0 flex-col">{side}</div></ResizablePanel>
    </ResizablePanelGroup> : <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      {/* Stacked (narrow) layout: the feed holds the composer, the one thing that always needs input, so it gets first
          claim on the available height instead of a flat rem value that ignores how tall the viewport actually is.
          The side panel keeps a fixed, smaller height below it and is reached with one scroll. */}
      <div className="flex min-h-[26rem] flex-1 flex-col">{feed}</div>
      <div className="flex h-[26rem] shrink-0 flex-col border-t border-border">{side}</div>
    </div>}
  </main>;
}
