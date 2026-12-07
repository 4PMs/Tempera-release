// The Asset Graph page: (1) kill the "환경 상세" shortcut button entirely —
// not just hidden, clicking does nothing either; (2) open on 취약점 관계
// (vulnerability relations) instead of 자산 구성, which is what it defaults to
// today for a single picked environment. The 자산 구성 tab itself stays usable;
// this only nudges the *first* view shown on a fresh mount of the toggle, so a
// deliberate later switch to 자산 구성 is never fought.
(() => {
  "use strict";
  const KILL_BUTTON = "환경 상세";

  const isKillTarget = (el) => el instanceof HTMLButtonElement && el.textContent.trim() === KILL_BUTTON;
  document.addEventListener("click", (event) => {
    const el = event.target instanceof Element ? event.target.closest("button") : null;
    if (el && isKillTarget(el)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);

  const disable = (el) => {
    // `hidden` alone loses to the button's own "inline-flex" utility class —
    // author CSS always beats the UA [hidden] rule regardless of specificity —
    // so an inline style is what actually makes it invisible.
    el.style.setProperty("display", "none", "important");
    el.hidden = true;
    el.disabled = true;
    el.tabIndex = -1;
    el.setAttribute("aria-hidden", "true");
  };

  let lastGroup = null;
  let correctedThisMount = false;

  const forceRelationsDefaultOnce = () => {
    const group = document.querySelector('[role="group"][aria-label="그래프 보기 방식"]');
    if (!group) { lastGroup = null; return; }
    if (group !== lastGroup) { lastGroup = group; correctedThisMount = false; }
    if (correctedThisMount) return;
    const buttons = [...group.querySelectorAll("button")];
    const topology = buttons.find((b) => b.textContent.trim().startsWith("자산 구성"));
    const relations = buttons.find((b) => b.textContent.trim() === "취약점 관계");
    if (!topology || !relations) return;
    if (topology.getAttribute("aria-pressed") === "true") relations.click();
    correctedThisMount = true;
  };

  const killButtons = () => { for (const button of document.querySelectorAll("button")) if (isKillTarget(button)) disable(button); };
  const apply = () => { killButtons(); forceRelationsDefaultOnce(); };

  new MutationObserver(apply).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["aria-pressed"],
  });
  // "환경 상세" can mount/unmount a few times as the page's data loads in
  // stages; the observer above catches each fresh mount almost instantly; this
  // only closes the last sliver of that race. It never touches the 취약점
  // 관계/자산 구성 toggle, so it can't fight a deliberate tab switch.
  setInterval(killButtons, 200);
  apply();
})();
