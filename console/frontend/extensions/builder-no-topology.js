// Keep the scenario builder focused on graph-based setup.
(() => {
  "use strict";
  const TARGET_BUTTON = "시나리오 조립";
  const TARGET_TAB = "자산 구성";
  const graphLabel = "그래프";
  const BLOCKED_ACTION = "이 그래프로 시나리오 조립";
  const isTargetButton = (el) => el instanceof HTMLButtonElement && el.textContent.trim() === TARGET_BUTTON;
  const isTargetTab = (el) => el instanceof HTMLButtonElement && el.textContent.trim().startsWith(TARGET_TAB) && el.closest('[role="group"][aria-label="보기"]') != null;
  const isBlockedAction = (el) => el instanceof HTMLButtonElement && el.textContent.trim() === BLOCKED_ACTION;
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("button") : null;
    if (el && (isTargetButton(el) || isTargetTab(el) || isBlockedAction(el))) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  const disable = (el) => { el.hidden = true; el.disabled = true; el.tabIndex = -1; el.setAttribute("aria-hidden", "true"); };
  const apply = () => {
    for (const button of document.querySelectorAll("button")) if (isTargetButton(button) || isTargetTab(button) || isBlockedAction(button)) disable(button);
    const views = document.querySelector('[role="group"][aria-label="보기"]');
    if (views) {
      const topology = [...views.querySelectorAll("button")].find(isTargetTab);
      if (topology?.getAttribute("aria-pressed") === "true") [...views.querySelectorAll("button")].find((button) => button.textContent.trim() === graphLabel)?.click();
    }
  };
  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-pressed"] });
  apply();
})();
