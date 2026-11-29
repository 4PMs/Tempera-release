// Remove only asset-configuration entry points; keep scenario builder navigation.
(() => {
  "use strict";
  const TARGET_TAB = "\uC790\uC0B0 \uAD6C\uC131";
  const BLOCKED_ACTION = "\uC774 \uADF8\uB798\uD504\uB85C \uC2DC\uB098\uB9AC\uC624 \uC870\uB9BD";
  const ONE_OFF_MODEL = "\uBAA8\uB378 \uCD94\uAC00";
  const isBlockedText = (el) => {
    const text = el.textContent?.trim();
    return text === TARGET_TAB || text === BLOCKED_ACTION || text === ONE_OFF_MODEL;
  };
  const disable = (el) => {
    el.hidden = true;
    el.setAttribute("aria-hidden", "true");
    if ("disabled" in el) el.disabled = true;
  };
  const apply = () => {
    for (const el of document.querySelectorAll("*")) {
      if (!isBlockedText(el)) continue;
      disable(el);
      const parent = el.closest("button, [role='tab']");
      if (parent) disable(parent);
    }
  };
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("button, [role='tab']") : null;
    if (el && isBlockedText(el)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true });
  apply();
})();
