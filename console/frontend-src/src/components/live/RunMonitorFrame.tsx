import { useEffect, useState, type ReactNode } from "react";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";

/** The same split Run monitor for every execution adapter. */
export function RunMonitorFrame({ header, summary, feed, side }: { header: ReactNode; /** A row under the header, outside the split, for what the Run is doing at a glance. */ summary?: ReactNode; feed: ReactNode; side: ReactNode }) {
  const [wide, setWide] = useState(() => window.matchMedia("(min-width: 1024px)").matches);
  useEffect(() => {
    const media = window.matchMedia("(min-width: 1024px)");
    const onChange = () => setWide(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  return <main className="flex min-h-0 flex-1 flex-col overflow-hidden bg-card">
    <header className="flex h-12 shrink-0 items-center gap-2.5 border-b border-border px-4">{header}</header>
    {summary}
    {wide ? <ResizablePanelGroup orientation="horizontal" className="min-h-0 flex-1">
      <ResizablePanel defaultSize="50%" minSize="30%">{feed}</ResizablePanel>
      <ResizableHandle />
      <ResizablePanel defaultSize="50%" minSize="30%"><div className="flex h-full min-h-0 flex-col">{side}</div></ResizablePanel>
    </ResizablePanelGroup> : <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="h-[34rem] shrink-0">{feed}</div>
      <div className="flex h-[34rem] shrink-0 flex-col border-t border-border">{side}</div>
    </div>}
  </main>;
}
