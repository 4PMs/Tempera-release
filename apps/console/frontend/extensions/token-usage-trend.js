(() => {
  document.documentElement.dataset.tokenTrendExtension = "loaded";
  const CACHE_MS = 5000;
  let cachedRuns = null;
  let fetchedAt = 0;
  let rendering = false;

  async function getRuns() {
    if (cachedRuns && Date.now() - fetchedAt < CACHE_MS) return cachedRuns;
    try {
      const response = await fetch("/api/runs?limit=200", { credentials: "same-origin" });
      if (!response.ok) return cachedRuns || [];
      const payload = await response.json();
      cachedRuns = Array.isArray(payload) ? payload : (payload.runs || payload.value || []);
      fetchedAt = Date.now();
      return cachedRuns;
    } catch {
      return cachedRuns || [];
    }
  }

  function findTokenCard() {
    const cards = document.querySelectorAll("[data-dashboard-kpi-row] > *");
    return [...cards].find((card, index) => index === 4 || /token/i.test(card.textContent || ""));
  }

  function findChart(card) {
    return [...card.querySelectorAll("div")].find((node) => {
      const classes = String(node.className || "");
      return classes.includes("border-dashed") && classes.includes("h-12");
    });
  }

  // Runs whose tokens were not measured (null) are left out; with none measured there is no average, not an average of 0.
  function tokenSummary(runs) {
    const tokenRuns = runs.filter((run) => run.tokens_total !== null && run.tokens_total !== undefined && run.tokens_total !== "" && Number.isFinite(Number(run.tokens_total)) && Number(run.tokens_total) > 0);
    const total = tokenRuns.reduce((sum, run) => sum + Number(run.tokens_total), 0);
    return { tokenRuns, average: tokenRuns.length ? Math.round(total / tokenRuns.length) : null };
  }

  function updateCustomerMetric(card, runs) {
    const { tokenRuns, average } = tokenSummary(runs);
    const metricKey = `${tokenRuns.length}:${average}`;
    if (card.dataset.tokenMetricKey === metricKey) return;
    card.dataset.tokenMetricKey = metricKey;
    const header = card.firstElementChild;
    const walker = header && document.createTreeWalker(header, NodeFilter.SHOW_TEXT);
    const labelNode = walker && walker.nextNode();
    if (labelNode) labelNode.nodeValue = "\ud3c9\uade0 \ud1a0\ud070/Run";
    const valueNode = card.querySelector(".text-3xl");
    if (valueNode) valueNode.textContent = average === null ? "—" : average.toLocaleString();
    const unitNode = valueNode?.parentElement?.querySelector(".text-xs");
    if (unitNode) unitNode.textContent = "\ud1a0\ud070";
    const footer = [...card.querySelectorAll("span")].find((node) => String(node.className || "").includes("mt-auto"));
    if (footer) footer.textContent = tokenRuns.length ? `\uae30\uac04 \ub0b4 ${tokenRuns.length}\uac1c Run \ud3c9\uade0` : "\uce21\uc815\ub41c \ud1a0\ud070\uc774 \uc5c6\uc2b5\ub2c8\ub2e4";
  }

  function renderChart(card, runs) {
    const chart = findChart(card);
    if (!chart) return;
    card.dataset.tokenTrendCard = "found";
    const points = runs
      .map((run) => ({ run, tokens: Number(run.tokens_total), time: Date.parse(run.started_at || run.created_at || "") }))
      .filter((item) => Number.isFinite(item.tokens) && item.tokens > 0 && Number.isFinite(item.time))
      .sort((a, b) => a.time - b.time)
      .slice(-14);
    const signature = points.map(({ run, tokens }) => `${run.run_id || "run"}:${tokens}`).join("|") || "empty";
    if (chart.dataset.tokenTrendKey === signature) return;
    chart.dataset.tokenTrend = "true";
    chart.dataset.tokenTrendKey = signature;
    if (!points.length) {
      // No Run with a token count: keep the dashed placeholder the other cards show, not an empty gap.
      chart.className = "h-12 w-full border-b border-dashed border-border";
      chart.replaceChildren();
      return;
    }
    chart.className = "h-12 w-full overflow-hidden";
    const width = 280;
    const height = 48;
    const padding = 4;
    const max = Math.max(...points.map(({ tokens }) => tokens), 1);
    const x = (index) => padding + index * ((width - padding * 2) / Math.max(points.length - 1, 1));
    const y = (value) => height - padding - (value / max) * (height - padding * 2);
    const polyline = points.map(({ tokens }, index) => `${x(index)},${y(tokens)}`).join(" ");
    const gradientId = "token-trend-gradient";
    const area = `${padding},${height - padding} ${polyline} ${x(points.length - 1)},${height - padding}`;
    chart.innerHTML = `<svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none" width="100%" height="48" role="img" aria-label="Token usage trend by run"><defs><linearGradient id="${gradientId}" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stop-color="#7c3aed" stop-opacity=".4"/><stop offset="95%" stop-color="#7c3aed" stop-opacity="0"/></linearGradient></defs><polygon points="${area}" fill="url(#${gradientId})"/><polyline points="${polyline}" fill="none" stroke="#7c3aed" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    card.dataset.tokenTrendCard = "rendered";
  }

  async function render() {
    if (rendering) return;
    const card = findTokenCard();
    if (!card) return;
    rendering = true;
    try {
      const runs = await getRuns();
      updateCustomerMetric(card, runs);
      renderChart(card, runs);
    } finally { rendering = false; }
  }

  render();
  window.setTimeout(render, 250);
  window.setTimeout(render, 1000);
  window.addEventListener("load", render, { once: false });
  setInterval(render, 5000);
  new MutationObserver(() => requestAnimationFrame(render)).observe(document.body, { childList: true, subtree: true });
  if (typeof module !== "undefined" && module.exports) module.exports = { tokenSummary };
})();
