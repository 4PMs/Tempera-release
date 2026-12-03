import { t } from "@/i18n";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { cellColor, techniqueRows, textOn, type Layer } from "./layers";

/** The techniques a layer colours as rows, highest score first: the same data as the matrix, for reading a number and sorting by it. */
export function TechniqueTable({ layer, query, onSelect, selectedId }: { layer: Layer; query: string; onSelect: (techniqueId: string) => void; selectedId?: string }) {
  const q = query.trim().toLowerCase();
  const rows = techniqueRows(layer).filter((row) => !q || `${row.id} ${row.name}`.toLowerCase().includes(q));
  if (rows.length === 0) return <div className="rounded-lg border border-dashed border-border px-6 py-14 text-center text-sm text-muted-foreground">{t("이 레이어에 점수가 매겨진 기법이 없습니다.")}</div>;
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-card">
      <Table>
        <TableHeader><TableRow><TableHead className="w-28">ID</TableHead><TableHead>{t("기법")}</TableHead><TableHead>{t("전술")}</TableHead><TableHead className="w-28 text-right">{layer.name}</TableHead><TableHead className="w-20 text-right">Run</TableHead></TableRow></TableHeader>
        <TableBody>
          {rows.map((row) => {
            const color = cellColor(layer, row.id);
            return (
              <TableRow key={row.id} onClick={() => onSelect(row.id)} data-state={row.id === selectedId ? "selected" : undefined} className="cursor-pointer">
                <TableCell className="font-mono text-xs">{row.id}</TableCell>
                <TableCell>{row.name}</TableCell>
                <TableCell className="text-muted-foreground">{row.tactics.join(" · ")}</TableCell>
                <TableCell className="text-right">{row.score != null ? <span className="inline-block min-w-12 rounded-full px-2 py-0.5 text-center text-xs font-medium tabular-nums" style={color ? { backgroundColor: color, color: textOn(color) } : undefined}>{row.score}{layer.scoreUnit ?? ""}</span> : "—"}</TableCell>
                <TableCell className="text-right tabular-nums">{row.runs || "—"}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
