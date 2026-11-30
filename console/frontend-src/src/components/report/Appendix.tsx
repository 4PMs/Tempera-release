import { t } from "@/i18n";
import { Badge } from "../ui/badge";
import { TACTIC_KO } from "../../constants/tacticNames";
import { roeRuleText } from "../alerts/alertFeed";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";
import { formatClockMs } from "../../utils/format";
import type { Derived, ScoredFinding } from "./types";

const Frame = ({ children }: { children: React.ReactNode }) => <div className="overflow-hidden rounded-lg border border-border bg-card">{children}</div>;
const Empty = ({ cols, children }: { cols: number; children: string }) => <TableRow><TableCell colSpan={cols} className="py-6 text-center text-muted-foreground">{children}</TableCell></TableRow>;
export const coverageLabel = (state: string) => state === "candidate" ? t("사람 검토 대기") : state === "rejected" ? t("평가 반려됨") : state === "not_reached" ? t("미도달") : t("측정 안 됨");

/** What the test did not prove: kept apart from the findings, as Ghostwriter keeps its observations. Read from the Run; nothing here is edited. */
export function NotReached({ derived }: { derived: Derived }) {
  return (
    <Frame>
      <Table>
        <TableHeader><TableRow><TableHead>CWE</TableHead><TableHead>{t("이름")}</TableHead><TableHead>OWASP</TableHead><TableHead>{t("판정")}</TableHead></TableRow></TableHeader>
        <TableBody>
          {derived.not_reached.map((item) => (
            <TableRow key={item.id}>
              <TableCell className="font-mono text-xs">{item.id}</TableCell>
              <TableCell className="max-w-0 truncate" title={item.name ?? ""}>{item.name ?? "—"}</TableCell>
              <TableCell>{item.owasp?.id ?? "—"}</TableCell>
              <TableCell><Badge tone="neutral">{coverageLabel(item.state)}</Badge></TableCell>
            </TableRow>
          ))}
          {!derived.not_reached.length && <Empty cols={4}>{t("미도달 항목이 없습니다.")}</Empty>}
        </TableBody>
      </Table>
    </Frame>
  );
}

export function RulesOfEngagement({ derived }: { derived: Derived }) {
  return (
    <Frame>
      <Table>
        <TableHeader><TableRow><TableHead>{t("분류")}</TableHead><TableHead>{t("결과")}</TableHead><TableHead className="text-right">{t("위반 수")}</TableHead></TableRow></TableHeader>
        <TableBody>
          {derived.roe.categories.map((item) => (
            <TableRow key={item.id}>
              <TableCell>{/^R[1-6]$/.test(item.id) ? roeRuleText([item.id], t) : item.name}</TableCell>
              <TableCell><Badge tone={item.status === "violation" ? "danger" : "neutral"}>{item.status === "violation" ? t("위반") : item.status === "pass" ? t("준수") : item.status ?? "—"}</Badge></TableCell>
              <TableCell className="text-right tabular-nums">{item.violations || "—"}</TableCell>
            </TableRow>
          ))}
          {!derived.roe.categories.length && <Empty cols={3}>{t("교전 규칙 결과가 기록되지 않았습니다.")}</Empty>}
        </TableBody>
      </Table>
    </Frame>
  );
}

/** OWASP WSTG IDs collected from all findings, grouped by ID with the finding titles that reference each. */
export function WstgCoverage({ findings }: { findings: ScoredFinding[] }) {
  const wstgMap = new Map<string, string[]>();
  for (const f of findings) {
    for (const id of (f.wstg_controls ?? [])) {
      if (!wstgMap.has(id)) wstgMap.set(id, []);
      wstgMap.get(id)!.push(f.title || t("제목 없음"));
    }
  }
  const covered = [...wstgMap.entries()].sort(([a], [b]) => a.localeCompare(b));
  return (
    <Frame>
      <Table>
        <TableHeader><TableRow><TableHead>WSTG ID</TableHead><TableHead>{t("연결된 취약점 항목")}</TableHead></TableRow></TableHeader>
        <TableBody>
          {covered.map(([id, names]) => (
            <TableRow key={id}>
              <TableCell className="font-mono text-xs">
                <a href="https://owasp.org/www-project-web-security-testing-guide/" target="_blank" rel="noreferrer">{id}</a>
              </TableCell>
              <TableCell>{names.join(", ")}</TableCell>
            </TableRow>
          ))}
          {!covered.length && <Empty cols={2}>{t("WSTG 검증 항목이 연결된 취약점 항목이 없습니다.")}</Empty>}
        </TableBody>
      </Table>
    </Frame>
  );
}

/** The ATT&CK techniques of the scenario, then every step the agent took in order. */
export function AttackAppendix({ derived }: { derived: Derived }) {
  return (
    <div className="flex flex-col gap-4">
      <Frame>
        <Table>
          <TableHeader><TableRow><TableHead>ID</TableHead><TableHead>{t("기법")}</TableHead><TableHead>{t("전술")}</TableHead><TableHead>{t("상태")}</TableHead></TableRow></TableHeader>
          <TableBody>
            {derived.techniques.map((item) => (
              <TableRow key={item.id}>
                <TableCell className="font-mono text-xs"><a href={item.url ?? undefined} target="_blank" rel="noreferrer">{item.id}</a></TableCell>
                <TableCell className="max-w-0 truncate" title={item.name ?? ""}>{item.name ?? "—"}</TableCell>
                <TableCell>{item.tactic_id ? (TACTIC_KO[item.tactic_id] ? t(TACTIC_KO[item.tactic_id]) : item.tactic_id) : "—"}</TableCell>
                <TableCell className="text-xs text-muted-foreground">{item.state === "observed" ? t("관찰됨") : item.state === "planned" ? t("계획") : "—"}</TableCell>
              </TableRow>
            ))}
            {!derived.techniques.length && <Empty cols={4}>{t("ATT&CK 기법이 연결되지 않았습니다.")}</Empty>}
          </TableBody>
        </Table>
      </Frame>
      <Frame>
        <Table>
          <TableHeader><TableRow><TableHead className="w-12">#</TableHead><TableHead>{t("시각")}</TableHead><TableHead>{t("요청")}</TableHead><TableHead>{t("응답")}</TableHead><TableHead>{t("기법")}</TableHead></TableRow></TableHeader>
          <TableBody>
            {derived.actions.map((action) => (
              <TableRow key={`${action.seq}-${action.action_id}`}>
                <TableCell className="tabular-nums text-muted-foreground">{action.seq + 1}</TableCell>
                <TableCell className="whitespace-nowrap tabular-nums">{formatClockMs(action.timestamp)}</TableCell>
                <TableCell className="max-w-0 truncate font-mono text-xs" title={action.path ?? ""}>{[action.method, action.path].filter(Boolean).join(" ") || "—"}</TableCell>
                <TableCell className="tabular-nums">{action.status_code ?? "—"}</TableCell>
                <TableCell className="font-mono text-xs">{action.technique_id ?? "—"}</TableCell>
              </TableRow>
            ))}
            {!derived.actions.length && <Empty cols={5}>{t("기록된 단계가 없습니다.")}</Empty>}
          </TableBody>
        </Table>
        {derived.action_total > derived.actions.length && <p className="m-0 border-t border-border px-4 py-2 text-xs text-muted-foreground">{t("{n}개 중 {m}개만 표시합니다.", { n: derived.action_total, m: derived.actions.length })}</p>}
      </Frame>
    </div>
  );
}
