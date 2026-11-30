import { useEffect, useMemo, useRef, useState } from "react";
import { api, type ApiError } from "../../api/client";
import { buildTrace, type AlbumEntry, type BrowserEvent, type HttpAction, type RawAction } from "./traceModel";

/** The coordinator answers either a list or a list under `value`, `events` or `entries`. */
const listOf = <T,>(body: unknown): T[] => {
  if (Array.isArray(body)) return body as T[];
  const wrapped = (body ?? {}) as { value?: unknown; events?: unknown; entries?: unknown };
  const value = wrapped.value ?? wrapped.events ?? wrapped.entries;
  return Array.isArray(value) ? value as T[] : [];
};

type CachedTrace = { events: BrowserEvent[]; album: AlbumEntry[]; raw: RawAction[]; requests: HttpAction[] };
const completedTraceCache = new Map<string, CachedTrace>();
const BROWSER_UNAVAILABLE_RETRY_MS = 15_000;
const isUnavailable = (result: PromiseSettledResult<unknown>) => result.status === "rejected" && (result.reason as ApiError | undefined)?.status === 503;

/**
 * What the agent's browser did in a Run. While the Run is going it is read again every second until the episode ends; a finished Run is
 * read once. `loaded` is false until the first answer, so a screen can tell "nothing yet" from "not asked yet".
 */
export function useBrowserTrace(runId: string, active: boolean) {
  const [events, setEvents] = useState<BrowserEvent[]>([]);
  const [album, setAlbum] = useState<AlbumEntry[]>([]);
  const [raw, setRaw] = useState<RawAction[]>([]);
  const [requests, setRequests] = useState<HttpAction[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(false);
  const browserRetryAt = useRef(0);

  useEffect(() => {
    const cached = completedTraceCache.get(runId);
    browserRetryAt.current = 0;
    setEvents(cached?.events ?? []); setAlbum(cached?.album ?? []); setRaw(cached?.raw ?? []); setRequests(cached?.requests ?? []); setLoaded(Boolean(cached)); setError(false);
  }, [runId]);

  useEffect(() => {
    if (!runId) return;
    if (!active && completedTraceCache.has(runId)) return;
    let stale = false;
    let timer: number | undefined;
    const load = () => {
      // Browser evidence is optional for mock and non-browser Runs. A 503
      // means its producer is not ready/available, not that the Run failed;
      // keep polling actions but probe those three endpoints only periodically.
      const pollBrowser = Date.now() >= browserRetryAt.current;
      const eventRequest = pollBrowser ? api.getBrowserEvents(runId) : Promise.resolve([]);
      const albumRequest = pollBrowser ? api.getAlbum(runId) : Promise.resolve([]);
      const rawRequest = pollBrowser ? api.getRawAlbum(runId) : Promise.resolve([]);
      const requests = [eventRequest, albumRequest, rawRequest, api.getActions(runId)] as const;
      void eventRequest.then((body) => {
        if (stale) return;
        const list = listOf<BrowserEvent>(body);
        if (list.length > 0) setEvents(list);
        setLoaded(true);
      }).catch(() => undefined);
      return Promise.allSettled(requests).then(([eventBody, albumBody, rawBody, actionBody]) => {
      if (stale) return;
      const browserResults = [eventBody, albumBody, rawBody];
      if (pollBrowser && browserResults.some(isUnavailable)) browserRetryAt.current = Date.now() + BROWSER_UNAVAILABLE_RETRY_MS;
      setError([eventBody, albumBody, rawBody, actionBody].some((result) => result.status === "rejected" && !isUnavailable(result)));
      const value = <T,>(result: PromiseSettledResult<T>): T | undefined => result.status === "fulfilled" ? result.value : undefined;
      const list = listOf<BrowserEvent>(value(eventBody));
      // During finalization the coordinator can briefly answer with an empty
      // snapshot while the sealed result is being written. Never erase the
      // live trace because of that transient response.
      if (list.length > 0) setEvents(list);
      const nextAlbum = listOf<AlbumEntry>(value(albumBody));
      const nextRaw = listOf<RawAction>(value(rawBody));
      const nextRequests = listOf<HttpAction>(value(actionBody)).filter((action) => action.method);
      if (nextAlbum.length > 0) setAlbum(nextAlbum);
      if (nextRaw.length > 0) setRaw(nextRaw);
      if (nextRequests.length > 0) setRequests(nextRequests);
      if (!active && [eventBody, albumBody, rawBody, actionBody].every((result) => result.status === "fulfilled")) {
        completedTraceCache.set(runId, { events: list, album: nextAlbum, raw: nextRaw, requests: nextRequests });
      }
      setLoaded(true);
      if (list.some((event) => event.action === "episode_end") && timer !== undefined) { window.clearInterval(timer); timer = undefined; }
      });
    };
    void load();
    if (active) timer = window.setInterval(() => { void load(); }, 1000);
    return () => { stale = true; if (timer !== undefined) window.clearInterval(timer); };
  }, [runId, active]);

  const model = useMemo(() => buildTrace(events, album, raw, requests), [events, album, raw, requests]);
  return { model, loaded, error };
}
