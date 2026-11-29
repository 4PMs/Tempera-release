// Remove only asset-configuration entry points; keep scenario builder navigation.
(() => {
  "use strict";
  const TARGET_TAB = "\uC790\uC0B0 \uAD6C\uC131";
  const BLOCKED_ACTION = "\uC774 \uADF8\uB798\uD504\uB85C \uC2DC\uB098\uB9AC\uC624 \uC870\uB9BD";
  const SAVED_MODEL_BUTTON = "\uBAA8\uB378 \uCD94\uAC00 (\uC800\uC7A5)";
  const MODEL_REQUIREMENT_TEXT = "Tempera Agent\uB97C \uC120\uD0DD\uD558\uB824\uBA74 \uBAA8\uB378\uC744 \uD558\uB098 \uC774\uC0C1 \uACE0\uB974\uC138\uC694.";
  const DUPLICATE_CAPABILITY_TEXT = [
    "Tempera Agent\uB294 HTTP \uC2DC\uB098\uB9AC\uC624\uB9CC \uC9C0\uC6D0\uD558\uBA70",
    "Tempera Agent HTTP \uB7F0\uD0C0\uC784\uC740 HTTP \uC2DC\uB098\uB9AC\uC624\uB9CC \uC9C0\uC6D0\uD569\uB2C8\uB2E4.",
    "\uC120\uD0DD\uD55C \uC2DC\uB098\uB9AC\uC624\uC758 \uC815\uCC45\uC774 HTTP \uC694\uCCAD(http_request)\uC744 \uD5C8\uC6A9\uD558\uC9C0 \uC54A\uC544"
  ];
  const HIDE_CONTAINER_TEXT = DUPLICATE_CAPABILITY_TEXT;
  const isBlockedText = (el) => {
    const text = el.textContent?.replace(/\s+/g, " ").trim();
    if (el.children.length > 0 && !el.matches("button, [role='tab']")) return false;
    // "\uC790\uC0B0 \uAD6C\uC131" also names the Asset Graph page's own, unrelated \uCDE8\uC57D\uC810 \uAD00\uACC4/\uC790\uC0B0
    // \uAD6C\uC131 toggle (\uC544\uC608 \uB2E4\uB978 \uD654\uBA74) \u2014 only the scenario builder's "\uBCF4\uAE30" switcher's
    // copy of that label is in scope here.
    if (text === TARGET_TAB) return el.closest('[role="group"][aria-label="\uBCF4\uAE30"]') != null;
    return text === BLOCKED_ACTION || text === SAVED_MODEL_BUTTON || text === MODEL_REQUIREMENT_TEXT ||
      DUPLICATE_CAPABILITY_TEXT.some((part) => text.includes(part));
  };
  const disable = (el) => {
    if (el.id === "section-agent" || el.closest("#section-agent")) return;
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
      const text = el.textContent?.replace(/\s+/g, " ").trim() || "";
      const target = HIDE_CONTAINER_TEXT.some((part) => text.includes(part))
        ? el.closest("[class*='border']") || el
        : el;
      disable(target);
      const parent = target.closest("button, [role='tab']");
      if (parent) disable(parent);
    }
    for (const el of document.querySelectorAll("div, section, p")) {
      if (el.id === "section-agent" || el.closest("#section-agent")) continue;
      const text = el.textContent?.replace(/\s+/g, " ").trim() || "";
      if (text.length > 600 || !HIDE_CONTAINER_TEXT.some((part) => text.includes(part))) continue;
      let node = el;
      while (node && node !== document.body) {
        const classes = typeof node.className === "string" ? node.className : "";
        if (classes.includes("border") && classes.includes("rounded")) { disable(node); break; }
        node = node.parentElement;
      }
    }
  };
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("button, [role='tab']") : null;
    if (el && isBlockedText(el)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true });
  apply();
})();
