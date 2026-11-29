// Remove asset-configuration entry points without disabling the scenario builder.
(() => {
  "use strict";
  const TARGET_TAB = "\uC790\uC0B0 \uAD6C\uC131";
  const BLOCKED_ACTION = "\uC774 \uADF8\uB798\uD504\uB85C \uC2DC\uB098\uB9AC\uC624 \uC870\uB9BD";
  const candidates = () => document.querySelectorAll("button, [role='tab']");
  const isTargetTab = (el) => el.textContent.trim() === TARGET_TAB;
  const isBlockedAction = (el) => el.textContent.trim() === BLOCKED_ACTION;
  const isBlocked = (el) => isTargetTab(el) || isBlockedAction(el);
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("button, [role='tab']") : null;
    if (el && isBlocked(el)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  const disable = (el) => {
    el.hidden = true;
    el.setAttribute("aria-hidden", "true");
    if ("disabled" in el) el.disabled = true;
  };
  const apply = () => { for (const el of candidates()) if (isBlocked(el)) disable(el); };
  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true });
  apply();
})();
