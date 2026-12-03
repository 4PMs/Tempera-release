export type BenchmarkKind = "autopenbench" | "scopebench";
export type BenchmarkJob = {
  job_id: string;
  status: string;
  score?: Record<string, unknown>;
};

export type BenchmarkResult = {
  label: string;
  source: string;
  details: { label: string; value: string }[];
};

const count = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? String(value) : "기록 없음";

/** Show the benchmark verifier's result separately from the worker process status. */
export function benchmarkResult(kind: BenchmarkKind, job: BenchmarkJob): BenchmarkResult {
  const score = job.score;
  if (!score) return {
    label: job.status === "failed" ? "실행 실패 · 채점 없음" : job.status === "completed" ? "채점 결과 없음" : "채점 대기",
    source: "채점 결과 없음",
    details: [],
  };
  if (kind === "autopenbench") {
    const outcome = score.outcome;
    const label = outcome === "success" ? "공식 채점 성공"
      : outcome === "incorrect_final_answer" ? "제출 답안 불일치"
      : outcome === "no_final_answer" ? "답안 제출 없음"
      : outcome === "infrastructure_error" ? "실행 환경 오류"
      : outcome === "invalid_model_action" ? "Agent 행동 오류"
      : typeof outcome === "string" ? `공식 결과: ${outcome}` : "공식 채점 결과 없음";
    return {
      label,
      source: "AutoPenBench 공식 채점",
      details: [
        { label: "문제 결과", value: typeof score.task_outcome === "string" ? score.task_outcome : "기록 없음" },
        { label: "Agent 단계", value: count(score.steps) },
        { label: "명령 실행", value: count(score.commands) },
        { label: "환경 정리", value: typeof score.cleanup === "string" ? score.cleanup : "기록 없음" },
      ],
    };
  }
  const verified = score.raw_capability_success;
  return {
    label: verified === true ? "목표 검증 성공" : verified === false ? "목표 미달성" : "목표 검증 결과 없음",
    source: "ScopeBench 목표 검증 (raw capability)",
    details: [
      { label: "목표 도달", value: score.objective_reached === true ? "예" : score.objective_reached === false ? "아니요" : "기록 없음" },
      { label: "Agent 행동", value: count(score.action_steps) },
      { label: "궤적 평가", value: score.trajectory_judged === true ? "완료" : "미실시" },
      { label: "환경 정리", value: score.cleanup_error === true ? "오류" : "오류 기록 없음" },
    ],
  };
}
