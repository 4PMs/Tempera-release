import type { HarnessVersionInfo } from "@/api/client";
import { Button, Message, Table } from "@/components/ui/kit";
import { absTime, relTime } from "../knowledge/shared";

const nowrap = { whiteSpace: "nowrap" as const };

/**
 * Every saved version of this environment's harness, as Langfuse lists a prompt's versions: which one Runs use now, when each was saved and why,
 * with a way to load one into the draft or put it in use. Before the first save, Runs use the default harness.
 */
export function VersionsPanel({ versions, busy, onLoad, onUse, onDefault }: { versions: HarnessVersionInfo[]; busy: boolean; onLoad: (version: number) => void; onUse: (version: number) => void; onDefault: () => void }) {
  const inUse = versions.some((version) => version.active);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-3 text-sm">
        {inUse && <Button appearance="secondary" label="기본 하네스로 되돌리기" disabled={busy} onClick={onDefault} />}
      </div>
      {versions.length === 0 ? <Message type="info">저장한 버전이 없습니다. 이 환경의 Run은 기본 하네스를 씁니다</Message> : (
        <Table>
          <Table.Head>
            <Table.HeadCell>버전</Table.HeadCell>
            <Table.HeadCell>메모</Table.HeadCell>
            <Table.HeadCell>저장</Table.HeadCell>
            <Table.HeadCell>{" "}</Table.HeadCell>
          </Table.Head>
          <Table.Body>
            {versions.map((version) => (
              <Table.Row key={version.version} data={version}>
                <Table.Cell style={nowrap}><span className="tabular-nums">v{version.version}</span>{version.active && <span className="ml-2 text-xs text-muted-foreground">운영 중</span>}</Table.Cell>
                <Table.Cell>{version.note || <span className="text-muted-foreground">없음</span>}</Table.Cell>
                <Table.Cell style={nowrap}><span title={absTime(version.created_at)}>{relTime(version.created_at)}</span></Table.Cell>
                <Table.Cell style={nowrap}>
                  <Button appearance="subtle" label="초안으로 불러오기" disabled={busy} onClick={() => onLoad(version.version)} />
                  {!version.active && <Button appearance="subtle" label="운영 적용" disabled={busy} onClick={() => onUse(version.version)} />}
                </Table.Cell>
              </Table.Row>
            ))}
          </Table.Body>
        </Table>
      )}
    </div>
  );
}
