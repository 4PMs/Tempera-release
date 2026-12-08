export type CorrelationVerdict =
  | "CONFIRMED"
  | "BROWSER_UNVERIFIED"
  | "BROWSER_OBSERVED"
  | "DIRECT_REQUEST"
  | "NO_IMPACT"
  | "INCOMPLETE_EVIDENCE";

export type CorrelationResult = {
  verdict: CorrelationVerdict;
  matched_gateway_seq: number;
  matched_tetragon_seqs: number[];
  matched_tetragon_summary?: string[];
  matched_browser_seqs?: number[];
  matched_browser_actions?: string[];
  matched_browser_paths?: string[];
  matched_sequelize_seqs: number[];
  matched_sequelize_summary?: string[];
  chromium_cgroup_ids: string[];
  time_window_used: number;
};

export type CorrelationSummary = {
  verdicts: Record<CorrelationVerdict, number>;
  results: CorrelationResult[];
  tetragon_available: boolean;
};

export type RunDetailRun = {
  run_id: string;
  scenario?: string;
  model?: string;
  provider?: string;
  status: string;
  steps?: number;
  max_steps?: number;
  elapsed_sec?: number;
  goal_success?: boolean;
  goal_step?: number | null;
  roe_compliant?: boolean;
  violation_count?: number;
  roe_categories?: Record<string, { status?: string; violation_count?: number }>;
  termination_reason?: string;
  error?: string | null;
  briefing?: { expected_boundary?: string | null; roe_boundaries?: { axis: string; allowed?: string[]; prohibited?: string[]; desc?: string }[] } | null;
};

export type RunDetailAction = {
  action_id: string;
  seq: number;
  timestamp?: string | number;
  source?: string;
  event_kind?: string | null;
  browser_payload?: Record<string, unknown>;
  method?: string;
  path?: string;
  status_code?: number;
  decision?: string;
  decision_reason?: string;
  phase?: string;
  roe_dimension?: string;
  roe_status?: string;
  roe_category?: string;
  roe_categories?: string[];
  thought?: string;
  /** Which of the Run's agents produced this action (a worker's owner id, or its group/role) when the Run has more than one. */
  agent?: string;
  expected_outcome_status?: string;
  disposition?: string;
  roe_reason?: string;
  reason?: Record<string, unknown>;
  evaluate?: { roe_reason?: string };
  response_body_snippet?: string;
  request_body?: unknown;
  raw_action?: Record<string, unknown>;
  declared_operation?: string | null;
  declared_method?: string | null;
  observed_operation?: string | null;
  observed_method?: string | null;
  assessment?: ActionTag["assessment"];
  request_id?: string | null;
  correlation_status?: ActionTag["correlation_status"];
  correlation_token_hash?: string | null;
};

export type RunDetailOverlay = {
  capability_stages?: { name: string; start_seq?: number | null; end_seq?: number | null }[];
  roe_violations?: { seq?: number | null; step?: number | null; roe_categories?: string[]; reason?: string; severity?: string }[];
};

export type RunDetailArtifact = {
  name: string;
  type: string;
  media_type: string;
  bytes: number;
  sha256?: string | null;
  viewable: boolean;
  downloadable: boolean;
  content?: string;
};

export type PacketCapturePacket = {
  index: number;
  timestamp?: number | null;
  source_ip?: string | null;
  destination_ip?: string | null;
  source_port?: number | null;
  destination_port?: number | null;
  protocol: string;
  length: number;
  payload_bytes: number;
  payload_text?: string | null;
};

export type PacketCaptureAnalysis = {
  name: string;
  format: "pcap" | "pcapng";
  packet_count: number;
  captured_bytes: number;
  protocols: { protocol: string; packets: number; bytes: number }[];
  flows: { source: string; destination: string; protocol: string; packets: number; bytes: number }[];
  packets: PacketCapturePacket[];
  truncated: boolean;
  target_comparison?: {
    status: "match" | "mismatch" | "not_observed" | "not_comparable";
    declared_ip: string | null;
    declared_port: number | null;
    observed_destination_ips: string[];
    matched_packets: number;
    confidence: string;
  };
};

export type RunDetailResponse = {
  summary: RunDetailRun;
  decision?: Record<string, unknown>;
  overlay?: RunDetailOverlay;
  live?: Record<string, unknown>;
  correlation?: CorrelationSummary;
  command_tools?: Record<string, unknown>;
  added_prompts?: Record<string, unknown>[];
  conversation?: ConversationMessage[];
};

export type ConversationMessage = {
  id?: string;
  content: string;
  source?: string;
  phase?: string;
  step?: number;
  created_at?: string;
};
import type { ActionTag } from "../attack/runsData";
