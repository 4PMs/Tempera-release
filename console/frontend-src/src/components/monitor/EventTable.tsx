import { t } from "@/i18n";
import { Time } from "@/components/ui/time";
import { Table } from "@/components/ui/kit";
import { shortRunId } from "../../utils/format";
import { StatusBadge } from "./EventSheet";
import type { AgentEvent } from "./events";
import { stepNo } from "../../utils/format";

/** The event list: the Table, one row per agent action. Clicking or pressing Enter on a row opens the inspector. */
export function EventTable({ events, selectedId, onSelect }: { events: AgentEvent[]; selectedId?: string; onSelect: (event: AgentEvent) => void }) {
  return (
    <Table stripeRows headType="inline">
      <Table.Head>
        <Table.HeadCell width={150}>{t("시각")}</Table.HeadCell>
        <Table.HeadCell width={110}>{t("상태")}</Table.HeadCell>
        <Table.HeadCell>{t("행동")}</Table.HeadCell>
        <Table.HeadCell width={90}>ATT&CK</Table.HeadCell>
        <Table.HeadCell width={160}>{t("시나리오")}</Table.HeadCell>
        <Table.HeadCell width={220}>Run</Table.HeadCell>
      </Table.Head>
      <Table.Body>
        {events.map((event) => (
          <Table.Row key={event.id} data={event} selected={event.id === selectedId} onClick={() => onSelect(event)}>
            <Table.Cell style={{ whiteSpace: "nowrap" }}><Time value={event.at} /></Table.Cell>
            <Table.Cell style={{ whiteSpace: "nowrap" }}><StatusBadge status={event.status} /></Table.Cell>
            <Table.Cell>
              <div style={{ minWidth: 0 }}>
                <span style={{ display: "block" }}>{event.thought ?? event.techniqueName ?? event.path ?? "—"}</span>
                {event.path && <span className="font-mono" style={{ display: "block", opacity: 0.7 }}>{event.method ? `${event.method} ` : ""}{event.path}</span>}
              </div>
            </Table.Cell>
            <Table.Cell className="font-mono">{event.techniqueId ?? "—"}</Table.Cell>
            <Table.Cell>{event.scenario}</Table.Cell>
            <Table.Cell truncate className="font-mono">{shortRunId(event.runId)}#{stepNo(event.seq)}</Table.Cell>
          </Table.Row>
        ))}
      </Table.Body>
    </Table>
  );
}
