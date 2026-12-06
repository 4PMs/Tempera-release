// The new Run form's help for "최대 단계" says an empty field means "the scenario's default". It does not: the form leaves max_steps out of the
// request (the empty string is dropped), and the backend then runs the Run without a step limit; it stops on verified completion, a stall,
// the budget, policy or the time limit (1000 steps is an emergency ceiling, reported as safety_step_limit). The text now says that.
(() => {
  "use strict";
  const TEXT = new Map([
    ["에이전트가 밟을 수 있는 단계의 상한. 비우면 시나리오의 기본값",
      "에이전트가 밟을 수 있는 단계의 상한. 비우면 단계 수로 제한하지 않고, 목표 달성·정체·토큰 예산·정책·시간 제한에서 멈춥니다"],
  ]);
  // The form's time limit is 120 by default and the preset "표준" sends 120, and the backend reads 120 as "not set": the Run gets its 900 second
  // default (runs/local_orchestrator.py, max_run_seconds). So a "120초" next to a token budget is never what the Run gets; 900 is. Only that
  // phrase is rewritten ("승인 대기 120초" is another field and stays). A typed 120 is the same as the default: the two cannot be told apart.
  const LIMIT = /(토큰 · )120(초|s)(?!\d)/;
  const NOTE = "타임아웃 120은 기본값으로 처리되어 900초가 적용됩니다. 120초로 제한할 수는 없습니다";
  const rename = () => {
    if (location.pathname !== "/start") return;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const value = node.nodeValue;
      if (!value) continue;
      // the number sits in a text node of its own, its unit in the next one: the context is the parent's text
      if (/^\s*120\s*$/.test(value) && LIMIT.test(node.parentElement?.textContent || "")) { node.nodeValue = value.replace("120", "900"); continue; }
      if (LIMIT.test(value)) { node.nodeValue = value.replace(LIMIT, "$1900$2"); continue; }
      if (value.indexOf("최대 단계") < 0 && value.indexOf("단계의 상한") < 0) continue;
      const replacement = TEXT.get(value.trim());
      if (replacement) node.nodeValue = replacement;
    }
    for (const input of document.querySelectorAll('input[aria-label="타임아웃"]')) {
      input.title = input.value === "120" || input.value === "" ? NOTE : "";
      const host = input.closest("div");
      if (!host || !input.parentElement) continue;
      const shown = input.value === "120" || input.value === "";
      let note = input.parentElement.parentElement?.querySelector("[data-timeout-note]");
      if (shown && !note) { note = document.createElement("div"); note.dataset.timeoutNote = ""; note.style.cssText = "margin-top:4px;font-size:12px;color:var(--muted-foreground)"; note.textContent = NOTE; input.parentElement.after(note); }
      else if (!shown && note) note.remove();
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
