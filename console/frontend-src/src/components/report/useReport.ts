import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { t } from "../../i18n";
import type { ReportDoc, ReportPayload } from "./types";

export type SaveState = "saved" | "dirty" | "saving" | "error" | "conflict" | "locked" | "review";

const AUTOSAVE_MS = 800;

/**
 * One Run's report as the editor holds it: the document being edited, saved by itself shortly after the last change (SysReptor and Ghostwriter
 * both save as you type). A save carries the revision the editor loaded, so a save from somewhere else is told apart from an ordinary one
 * instead of being overwritten. A kept version is shown read-only beside the live document.
 */
export function useReport(runId: string) {
  const [payload, setPayload] = useState<ReportPayload>();
  const [doc, setDoc] = useState<ReportDoc>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [snapshot, setSnapshot] = useState<ReportPayload>();
  const revisionRef = useRef(0);
  const docRef = useRef<ReportDoc | undefined>(undefined);
  const editRef = useRef(0);
  const savingRef = useRef(false);
  const timerRef = useRef<number | undefined>(undefined);

  const adopt = useCallback((next: ReportPayload) => {
    revisionRef.current = next.revision;
    docRef.current = next.doc;
    setPayload(next);
    setDoc(next.doc);
  }, []);

  const load = useCallback(() => {
    window.clearTimeout(timerRef.current);
    setLoading(true); setError(""); setSnapshot(undefined);
    return api.getReport(runId)
      .then((next: ReportPayload) => { editRef.current = 0; adopt(next); setSaveState("saved"); })
      .catch((cause: unknown) => setError(cause instanceof Error ? cause.message : t("리포트를 불러오지 못했습니다.")))
      .finally(() => setLoading(false));
  }, [runId, adopt]);

  useEffect(() => { void load(); return () => window.clearTimeout(timerRef.current); }, [load]);

  const save = useCallback(async () => {
    const current = docRef.current;
    if (!current || savingRef.current) return;
    savingRef.current = true;
    const sent = editRef.current;
    const revision = revisionRef.current;
    setSaveState("saving");
    try {
      const doc = current;
      const { status, body } = await api.saveReport(runId, revision, doc);
      if (status === 200) {
        revisionRef.current = (body as ReportPayload).revision;
        // Keep what was typed while the save was in flight; the server's copy only replaces the document when nothing changed since.
        if (editRef.current === sent) { docRef.current = (body as ReportPayload).doc; setDoc((body as ReportPayload).doc); }
        setPayload(body as ReportPayload);
        setSaveState(editRef.current === sent ? "saved" : "dirty");
      } else if (status === 409) {
        const reason = (body as { detail?: { error?: string } }).detail?.error;
        setSaveState(reason === "finished" ? "locked" : reason === "findings_unreviewed" || reason === "assessment_unreviewed" ? "review" : reason === "ai_unreviewed" ? "error" : "conflict");
      } else {
        setSaveState("error");
      }
    } catch {
      setSaveState("error");
    } finally {
      savingRef.current = false;
      if (editRef.current !== sent && timerRef.current === undefined) timerRef.current = window.setTimeout(() => { timerRef.current = undefined; void save(); }, AUTOSAVE_MS);
    }
  }, [runId]);

  /** Change the document. `now` saves at once (a status change); otherwise the save waits for a pause in typing. */
  const update = useCallback((change: (current: ReportDoc) => ReportDoc, now = false) => {
    if (!docRef.current) return;
    const next = change(docRef.current);
    docRef.current = next;
    editRef.current += 1;
    setDoc(next);
    setSaveState("dirty");
    window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => { timerRef.current = undefined; void save(); }, now ? 0 : AUTOSAVE_MS);
  }, [save]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (editRef.current && (saveState === "dirty" || saveState === "saving")) event.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [saveState]);

  const keepVersion = useCallback(async (description: string) => {
    window.clearTimeout(timerRef.current);
    timerRef.current = undefined;
    await save();
    await api.createReportVersion(runId, description);
    const next: ReportPayload = await api.getReport(runId);
    revisionRef.current = next.revision;
    setPayload(next);
  }, [runId, save]);

  const openVersion = useCallback(async (version: number | null) => {
    if (version == null) { setSnapshot(undefined); return; }
    try { setSnapshot(await api.getReportVersion(runId, version)); } catch (cause) { setError(cause instanceof Error ? cause.message : t("버전을 불러오지 못했습니다.")); }
  }, [runId]);

  return { payload, doc, loading, error, saveState, snapshot, update, reload: load, keepVersion, openVersion };
}
