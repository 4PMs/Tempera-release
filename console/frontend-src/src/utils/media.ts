import { API_BASE_URL } from "../api/client";

/** Basename guard: backend media routes reject slashes (403 otherwise). */
const basename = (file: string) => file.replaceAll("\\", "/").split("/").pop() || file;

const runUrl = (runId: string, suffix: string) =>
  `${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/media/${suffix}`;

/** Single-file episode media: /api/runs/{id}/media/{filename} */
export const runMediaUrl = (runId: string, filename: string) =>
  runUrl(runId, encodeURIComponent(basename(filename)));

/** Latest atomically-written live frame: /api/runs/{id}/media/latest.jpg */
export const liveStreamUrl = (runId: string, cacheKey = Date.now()) =>
  `${runUrl(runId, "latest.jpg")}?t=${cacheKey}`;

/** Where the pressable things of the live page are, written beside the live frame: /api/runs/{id}/media/latest.json */
export const liveMarksUrl = (runId: string, cacheKey = Date.now()) =>
  `${runUrl(runId, "latest.json")}?t=${cacheKey}`;

/** Album frame: /api/runs/{id}/media/album/{filename} */
export const albumMediaUrl = (runId: string, file: string) =>
  `${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/media/album/${encodeURIComponent(basename(file))}`;

/** Raw before/after evidence: /api/runs/{id}/media/raw/{filename} */
export const rawMediaUrl = (runId: string, file: string) =>
  `${API_BASE_URL}/api/runs/${encodeURIComponent(runId)}/media/raw/${encodeURIComponent(basename(file))}`;
