(() => {
  let cache = null;
  let fetchedAt = 0;
  let busy = false;

  async function load() {
    if (cache && Date.now() - fetchedAt < 5000) return cache;
    try {
      const [runsResponse, alertsResponse] = await Promise.all([
        fetch("/api/runs?limit=200", { credentials: "same-origin" }),
        fetch("/api/alerts?runs=200&limit=2000", { credentials: "same-origin" }),
      ]);
      const runsPayload = runsResponse.ok ? await runsResponse.json() : [];
      const alertsPayload = alertsResponse.ok ? await alertsResponse.json() : {};
      const runs = Array.isArray(runsPayload) ? runsPayload : (runsPayload.runs || runsPayload.value || []);
      const alerts = Array.isArray(alertsPayload) ? alertsPayload : (alertsPayload.alerts || alertsPayload.value || []);
      cache = { runs, alerts };
      fetchedAt = Date.now();
      return cache;
    } catch {
      return cache || { runs: [], alerts: [] };
    }
  }

  function chartFor(card) {
    return card ? [...card.querySelectorAll("div")].find((node) => String(node.className || "").includes("border-dashed")) : undefined;
  }

  // Only what was measured counts: a Run with no goal flag is not a miss, and a finding nobody accepted is not a confirmed one.
  function measuredReach(runs) {
    return runs.filter((run) => typeof run.goal_success === "boolean");
  }

  function reachRate(runs) {
    const measured = measuredReach(runs);
    if (!measured.length) return null;
    return Math.round((measured.filter((run) => run.goal_success === true).length / measured.length) * 100);
  }

  function confirmedFindingCount(run) {
    const assessment = run.assessment;
    if (!assessment || assessment.conclusion !== "finding_confirmed" || assessment.review_status !== "accepted") return 0;
    return Array.isArray(assessment.findings) ? assessment.findings.length : 0;
  }

  function pointsFor(runs, alerts, kind) {
    const rows = (kind === "reach" ? measuredReach(runs) : runs).map((run) => ({
      day: String(run.started_at || "").slice(0, 10),
      time: Date.parse(run.started_at || ""),
      run,
    })).filter((row) => row.day.length === 10 && Number.isFinite(row.time)).sort((a, b) => a.time - b.time).slice(-14);
    const alertDays = new Map();
    for (const alert of alerts) {
      const day = String(alert.timestamp || alert.event_at || "").slice(0, 10);
      if (day) alertDays.set(day, (alertDays.get(day) || 0) + 1);
    }
    return rows.map((row) => {
      let value = 0;
      if (kind === "reach") value = row.run.goal_success === true ? 100 : 0;
      if (kind === "action") value = alertDays.get(row.day) || 0;
      if (kind === "finding") value = confirmedFindingCount(row.run);
      return { ...row, value };
    });
  }

  function draw(card, points, kind) {
    const chart = chartFor(card);
    if (!chart || !points.length) return;
    // A series of zeros is no trend: the card keeps its dashed placeholder instead of a flat line that reads as a measurement.
    if (points.every((point) => point.value === 0)) return;
    const signature = `${kind}:${points.map((point) => `${point.day}:${point.value}`).join("|")}`;
    if (chart.dataset.kpiTrendKey === signature) return;
    chart.dataset.kpiTrendKey = signature;
    chart.dataset.kpiConnected = "true";
    chart.className = "h-12 w-full overflow-hidden";
    const width = 280;
    const height = 48;
    const padding = 4;
    const max = Math.max(...points.map((point) => point.value), kind === "reach" ? 100 : 1);
    const x = (index) => padding + index * ((width - padding * 2) / Math.max(points.length - 1, 1));
    const y = (value) => height - padding - (value / max) * (height - padding * 2);
    const line = points.map((point, index) => `${x(index)},${y(point.value)}`).join(" ");
    const gradientId = `kpi-gradient-${kind}`;
    const area = `${padding},${height - padding} ${line} ${x(points.length - 1)},${height - padding}`;
    chart.innerHTML = `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" width="100%" height="48" role="img" aria-label="KPI trend"><defs><linearGradient id="${gradientId}" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stop-color="#64748b" stop-opacity=".4"/><stop offset="95%" stop-color="#64748b" stop-opacity="0"/></linearGradient></defs><polygon points="${area}" fill="url(#${gradientId})"/><polyline points="${line}" fill="none" stroke="#64748b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }

  function updateReachMetric(card, runs) {
    if (!card) return;
    const value = card.querySelector(".text-3xl");
    if (!value) return;
    const rate = reachRate(runs);
    value.textContent = rate === null ? "—" : String(rate);
    value.dataset.kpiValue = rate === null ? "reach-unmeasured" : "reach-rate";
  }

  async function render() {
    if (busy) return;
    const row = document.querySelector("[data-dashboard-kpi-row]");
    if (!row) return;
    const direct = [...row.children];
    const cards = [direct[0], direct[1], direct[2]?.querySelector("button")].filter(Boolean);
    busy = true;
    try {
      const { runs, alerts } = await load();
      draw(cards[0], pointsFor(runs, alerts, "finding"), "finding");
      draw(cards[1], pointsFor(runs, alerts, "reach"), "reach");
      draw(cards[2], pointsFor(runs, alerts, "action"), "action");
      updateReachMetric(cards[1], runs);
    } finally { busy = false; }
  }

  render();
  setTimeout(render, 250);
  setTimeout(render, 1000);
  setInterval(render, 5000);
  new MutationObserver(() => requestAnimationFrame(render)).observe(document.body, { childList: true, subtree: true });
  if (typeof module !== "undefined" && module.exports) module.exports = { pointsFor, reachRate, confirmedFindingCount };
})();
