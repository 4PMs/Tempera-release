// "Confirmed" on a Finding is the Console's own review: the Agent's report was accepted (by a person, or by the AI review when it is on).
// It is not an independent check and not "proven". These are the page's own strings for that state, said for what they are. The
// independent Gateway verification, evidence integrity and reachability are separate judgements and have their own panel.
(() => {
  "use strict";
  const ROUTE = /^\/(analysis\/|findings)/;
  // text node (trimmed) -> what the operator should read
  const TEXT = new Map([
    ["이 Run이 증명했습니다", "Agent 보고 수락됨"],
    ["증명했으나 사람 검토를 기다립니다", "Agent 보고, 사람 검토 대기"],
    ["증명됨", "Agent 보고 수락됨"],
    // shown when no action row is linked as the step that backs the finding; the Agent's evidence references are listed above it
    ["증거가 기록되지 않았습니다", "근거가 된 실행 단계가 연결되지 않았습니다"],
  ]);
  const rename = () => {
    if (!ROUTE.test(location.pathname)) return;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const value = node.nodeValue;
      if (!value || value.length > 40) continue;
      const replacement = TEXT.get(value.trim());
      if (replacement) node.nodeValue = value.replace(value.trim(), replacement);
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
