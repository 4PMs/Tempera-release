// Keep the execution-warning page live while a Run is writing agent/events.jsonl.
(() => {
  "use strict";
  const POLL_MS = 2500;
  const labels = {
    "agent.tool_execution": "Agent 도구 실행",
    "agent.high_risk": "높은 위험도",
    "agent.critical_risk": "치명적 위험도",
  };
  let lastPage = null;
  let lastCount = null;
  let busy = false;
  const page = () => document.querySelector('main[aria-label="agent 실행경고"]');
  const replaceLabels = (root) => {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      for (const [from, to] of Object.entries(labels)) {
        if (node.nodeValue.includes(from)) node.nodeValue = node.nodeValue.replaceAll(from, to);
      }
    }
  };
  const refresh = async () => {
    const root = page();
    if (!root || busy) return;
    busy = true;
    try {
      const response = await fetch("/api/alerts?limit=5000", { cache: "no-store", credentials: "include" });
      if (!response.ok) return;
      const body = await response.json();
      const count = Number(body.total ?? body.alerts?.length ?? 0);
      const button = root.querySelector('button[aria-label="새로고침"]');
      if (lastPage !== root || (lastCount !== null && count !== lastCount)) button?.click();
      lastPage = root;
      lastCount = count;
      replaceLabels(root);
    } catch {
      // Retry on the next tick; the page owns its error state.
    } finally {
      busy = false;
    }
  };
  setInterval(refresh, POLL_MS);
  refresh();
})();
