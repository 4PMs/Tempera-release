import { t } from "@/i18n";
import { cn } from "@/lib/utils";
import { Minus, Plus } from "@/components/ui/icons";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { Switch } from "@/components/ui/shadcn/switch";
import type { LayoutKind } from "./layout.ts";
import { NODE_KINDS, type NodeKind } from "./model.ts";
import { KIND_LABEL, iconPath } from "./style.ts";

/** The graph controls along the bottom edge: layout, labels, zoom, and the picture as JSON. One control family, one height. */
export function Controls({ layout, onLayout, labels, onLabels, onZoomIn, onZoomOut, onFit, onExport }: {
  layout: LayoutKind;
  onLayout: (layout: LayoutKind) => void;
  labels: boolean;
  onLabels: (on: boolean) => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
  onExport: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={layout} aria-label={t("레이아웃")} className="w-40" onChange={(event) => onLayout(event.target.value as LayoutKind)}>
        <option value="force">{t("관계 기반 배치")}</option>
        <option value="layers">{t("종류별 열 배치")}</option>
      </Select>
      <label className="flex items-center gap-2 text-sm text-muted-foreground">
        <Switch checked={labels} onCheckedChange={onLabels} aria-label={t("라벨")} />
        {t("라벨")}
      </label>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <div className="flex items-center gap-1">
        <Button variant="outline" size="icon" aria-label={t("확대")} onClick={onZoomIn}><Plus className="size-4" /></Button>
        <Button variant="outline" size="icon" aria-label={t("축소")} onClick={onZoomOut}><Minus className="size-4" /></Button>
        <Button variant="outline" onClick={onFit}>{t("전체 맞춤")}</Button>
      </div>
      <Button variant="outline" onClick={onExport}>{t("JSON 내보내기")}</Button>
    </div>
  );
}

/** The node kinds, with how many of each there are; pressing one hides or shows it. A kind is told apart by its icon, colour is left to severity. */
export function Legend({ counts, hidden, onToggle }: { counts: Record<NodeKind, number>; hidden: Set<NodeKind>; onToggle: (kind: NodeKind) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1" role="group" aria-label={t("노드 종류")}>
      {NODE_KINDS.filter((kind) => counts[kind] > 0).map((kind) => {
        const off = hidden.has(kind);
        return (
          <button key={kind} type="button" aria-pressed={!off} onClick={() => onToggle(kind)} className="flex h-[30px] items-center gap-2 rounded-lg border-0 bg-transparent px-2.5 text-sm text-foreground shadow-none outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring">
            <svg viewBox="0 0 24 24" className={cn("size-4 shrink-0 text-muted-foreground", off && "opacity-40")} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden dangerouslySetInnerHTML={{ __html: iconPath(kind) }} />
            <span className={cn(off && "text-muted-foreground line-through")}>{t(KIND_LABEL[kind])}</span>
            <span className="text-xs tabular-nums text-muted-foreground">{counts[kind]}</span>
          </button>
        );
      })}
    </div>
  );
}
