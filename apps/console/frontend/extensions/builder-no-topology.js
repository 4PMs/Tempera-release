// Remove only asset-configuration entry points; keep scenario builder navigation.
(() => {
  "use strict";
  const TARGET_TAB = "\uC790\uC0B0 \uAD6C\uC131";
  const BLOCKED_ACTION = "\uC774 \uADF8\uB798\uD504\uB85C \uC2DC\uB098\uB9AC\uC624 \uC870\uB9BD";
  // A later edit here (not this one) started hiding the "Tempera Agent\uB294 HTTP
  // \uC2DC\uB098\uB9AC\uC624\uB9CC \uC9C0\uC6D0..." banner and the "\uBAA8\uB378 \uCD94\uAC00 (\uC800\uC7A5)" button. That banner is the
  // ONLY place the console explains why Start is disabled when a scenario's
  // policy doesn't allow http_request \u2014 hiding it left the Start button
  // looking broken with no reason given. Restored; this file only removes the
  // asset-configuration entry points again.
  const isBlockedText = (el) => {
    const text = el.textContent?.replace(/\s+/g, " ").trim();
    if (el.children.length > 0 && !el.matches("button, [role='tab']")) return false;
    // "\uC790\uC0B0 \uAD6C\uC131" also names the Asset Graph page's own, unrelated \uCDE8\uC57D\uC810 \uAD00\uACC4/\uC790\uC0B0
    // \uAD6C\uC131 toggle (\uC544\uC608 \uB2E4\uB978 \uD654\uBA74) \u2014 only the scenario builder's "\uBCF4\uAE30" switcher's
    // copy of that label is in scope here.
    if (text === TARGET_TAB) return el.closest('[role="group"][aria-label="\uBCF4\uAE30"]') != null;
    return text === BLOCKED_ACTION;
  };
  const disable = (el) => {
    // `hidden` loses to the element's own "flex"/"inline-flex" utility class \u2014
    // author CSS always beats the UA [hidden] rule \u2014 so force it with an
    // inline style too.
    el.style.setProperty("display", "none", "important");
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
