// The new Run form's help for "최대 단계" says an empty field means "the scenario's default". It does not: the form leaves max_steps out of the
// request (the empty string is dropped), and the backend then runs the Run without a step limit; it stops on verified completion, a stall,
// the budget, policy or the time limit (1000 steps is an emergency ceiling, reported as safety_step_limit). The text now says that.
(() => {
  "use strict";
  const TEXT = new Map([
    ["에이전트가 밟을 수 있는 단계의 상한. 비우면 시나리오의 기본값",
      "에이전트가 밟을 수 있는 단계의 상한. 비우면 단계 수로 제한하지 않고, 목표 달성·정체·토큰 예산·정책·시간 제한에서 멈춥니다"],
  ]);
  const rename = () => {
    if (location.pathname !== "/start") return;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const value = node.nodeValue;
      if (!value || value.indexOf("최대 단계") < 0 && value.indexOf("단계의 상한") < 0) continue;
      const replacement = TEXT.get(value.trim());
      if (replacement) node.nodeValue = replacement;
    }
  };
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; rename(); });
  }).observe(document.body, { childList: true, subtree: true });
  rename();
})();
