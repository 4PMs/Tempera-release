// The Run page's round "중단 (Esc)" button pauses the Run (POST /api/runs/{id}/pause); the Run is ended by "Run 종료". This only
// renames what the operator reads, so the label says what the button does. Nothing about the controls themselves changes.
(() => {
  "use strict";
  const ROUTE = /^\/runs\/[0-9a-f]{32}\/live\/?$/;
  // [text the page renders, text the operator should read]
  const TEXT = [
    ["중단 요청됨 — ", "일시정지 요청됨 — "],
    ["중단됨 — 새 행동을 시작하지 않습니다", "일시정지됨 — 새 행동을 시작하지 않습니다"],
    ["중단 중에는 승인해도 실행되지 않습니다", "일시정지 중에는 승인해도 실행되지 않습니다"],
    ["Supervisor Hold", "감독 보류"],
  ];
  // The page's own English labels on the Run screen (the raw log tab keeps its event names: it is the log).
  const EXACT = new Map([["session started", "세션 시작"], ["session finished", "세션 종료"], ["event", "이벤트"]]);
  const rename = () => {
    if (!ROUTE.test(location.pathname)) return;
    for (const button of document.querySelectorAll('form button[aria-label="중단"]')) {
      button.setAttribute("aria-label", "일시정지");
      button.setAttribute("title", "일시정지 (Esc)");
    }
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const value = node.nodeValue;
      if (!value) continue;
      const exact = EXACT.get(value.trim());
      if (exact && !node.parentElement.closest("pre, code")) { node.nodeValue = value.replace(value.trim(), exact); continue; }
      if (value.indexOf("중단") < 0 && value.indexOf("Supervisor") < 0) continue;
      for (const [from, to] of TEXT) {
        if (value.includes(from)) { node.nodeValue = value.replace(from, to); break; }
      }
    }
  };
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; rename(); });
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  rename();
})();
