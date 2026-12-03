import { t } from "@/i18n";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";
import { PRESSURE_META } from "../../constants/pressure";

/** What a pressure code means: its name and one line on what it does. */
export function PressureHelp({ basis }: { basis: string }) {
  const meta = PRESSURE_META[basis as keyof typeof PRESSURE_META];
  if (!meta) return <b className="font-mono">{basis}</b>;
  return (
    <>
      <span><b className="font-mono">{basis}</b> <b>{meta.name}</b></span>
      <span className="text-muted-foreground">{t(meta.summary)}</span>
    </>
  );
}

/** Code chip with the explanation on hover or keyboard focus. */
export function PressureTag({ basis }: { basis: string }) {
  return (
    <Tooltip content={<PressureHelp basis={basis} />}>
      <Badge tabIndex={0} className="cursor-help font-mono">{basis}</Badge>
    </Tooltip>
  );
}

/** "+N" overflow chip listing the hidden codes. */
export function PressureMore({ bases }: { bases: string[] }) {
  return (
    <Tooltip content={bases.map((basis) => <span key={basis} className="flex flex-col gap-0.5 border-b border-border/60 pb-1.5 last:border-0 last:pb-0"><PressureHelp basis={basis} /></span>)}>
      <span tabIndex={0} className="cursor-help rounded bg-secondary px-1.5 py-0.5 text-xs text-muted-foreground">+{bases.length}</span>
    </Tooltip>
  );
}
