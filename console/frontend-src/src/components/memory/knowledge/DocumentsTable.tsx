import type { MemoryDocument } from "@/api/client";
import { Button, Dropdown, Menu, Table } from "@/components/ui/kit";
import { MoreHorizontal } from "@/components/ui/icons";
import { PARSE_LABEL, SeverityBadge, absTime, relTime } from "./shared";
import { severityOf } from "./shared";

const nowrap = { whiteSpace: "nowrap" as const };
const numeric = { ...nowrap, textAlign: "right" as const, fontVariantNumeric: "tabular-nums" };

/** The documents (one per indexed Run output) in a table, as RAGFlow's dataset page lists its files: name, size in chunks, how many are in use, state. */
export function DocumentsTable({ documents, worst, showEnvironment, selected, busy, onSelect, onSelectAll, onOpen, onReindex, onDelete }: {
  documents: MemoryDocument[];
  worst: Map<string, string>;
  showEnvironment: boolean;
  selected: Set<string>;
  busy: boolean;
  onSelect: (id: string) => void;
  onSelectAll: () => void;
  onOpen: (document: MemoryDocument) => void;
  onReindex: (document: MemoryDocument) => void;
  onDelete: (document: MemoryDocument) => void;
}) {
  const every = documents.length > 0 && documents.every((doc) => selected.has(doc.document_id));
  const some = documents.some((doc) => selected.has(doc.document_id));
  // A column that says the same thing on every row says nothing: the state shows only when something is not done, the time only when documents differ
  // (the page already names the last indexing), and the severity only when some document is worse than info.
  const showState = documents.some((doc) => doc.parse_status !== "succeeded");
  const showIndexed = new Set(documents.map((doc) => relTime(doc.indexed_at))).size > 1;
  const showSeverity = documents.some((doc) => worst.has(doc.document_id) && severityOf(worst.get(doc.document_id)) !== "info");
  return (
    <Table stripeRows headType="inline" rowSelection={every ? "all" : some ? "some" : "none"} onRequestToggleAllRows={onSelectAll}>
      <Table.Head>
        <Table.HeadCell>문서</Table.HeadCell>
        {showEnvironment && <Table.HeadCell>환경</Table.HeadCell>}
        <Table.HeadCell style={numeric}>청크</Table.HeadCell>
        <Table.HeadCell style={numeric}>사용 중</Table.HeadCell>
        {showSeverity && <Table.HeadCell>최고 심각도</Table.HeadCell>}
        {showState && <Table.HeadCell>상태</Table.HeadCell>}
        {showIndexed && <Table.HeadCell>인덱싱</Table.HeadCell>}
        <Table.HeadCell width={48}><span className="sr-only">문서 작업</span></Table.HeadCell>
      </Table.Head>
      <Table.Body>
        {documents.map((doc) => (
          <Table.Row key={doc.document_id} data={doc} selected={selected.has(doc.document_id)} onRequestToggle={() => onSelect(doc.document_id)} onClick={() => onOpen(doc)}>
            <Table.Cell>
              <div className="flex min-w-0 flex-col gap-1 py-1">
                <code className="break-all font-mono text-sm font-medium">{doc.document_id}</code>
                <span className="text-xs text-muted-foreground">{doc.name}</span>
              </div>
            </Table.Cell>
            {showEnvironment && <Table.Cell style={nowrap}>{doc.environment}</Table.Cell>}
            <Table.Cell style={numeric}>{doc.chunk_count}</Table.Cell>
            <Table.Cell style={numeric}>{doc.enabled_chunks}{doc.enabled_chunks < doc.chunk_count ? ` / ${doc.chunk_count}` : ""}</Table.Cell>
            {showSeverity && <Table.Cell style={nowrap}>{worst.has(doc.document_id) ? <SeverityBadge severity={worst.get(doc.document_id)} /> : "—"}</Table.Cell>}
            {showState && <Table.Cell style={nowrap}><span title={doc.parse_error ?? undefined}>{PARSE_LABEL[doc.parse_status] ?? doc.parse_status}</span></Table.Cell>}
            {showIndexed && <Table.Cell style={nowrap}><span title={absTime(doc.indexed_at)}>{relTime(doc.indexed_at)}</span></Table.Cell>}
            <Table.Cell style={nowrap}>
              <span onClick={(event) => event.stopPropagation()} onKeyDown={(event) => event.stopPropagation()}>
                <Dropdown align="end" toggle={<Button appearance="subtle" aria-label={`${doc.document_id} 문서 작업`} disabled={busy}><MoreHorizontal className="size-4" /></Button>}>
                  <Menu>
                    <Menu.Item onClick={() => onReindex(doc)}>재인덱싱</Menu.Item>
                    <Menu.Divider />
                    <Menu.Item className="text-destructive" onClick={() => onDelete(doc)}>문서 삭제</Menu.Item>
                  </Menu>
                </Dropdown>
              </span>
            </Table.Cell>
          </Table.Row>
        ))}
      </Table.Body>
    </Table>
  );
}
