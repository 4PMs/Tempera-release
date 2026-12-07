// The environment switcher names the same "all environments" idea two ways
// in one menu: the selector item says "전체 환경", its own "view all" link
// says "모든 환경 보기". Unify on "전체" to match the selector above it.
(() => {
  "use strict";
  const FROM = "모든 환경 보기";
  const TO = "전체 환경 보기";

  const apply = () => {
    for (const el of document.querySelectorAll("*")) {
      if (el.children.length > 0) continue;
      if (el.textContent.trim() === FROM) el.textContent = TO;
    }
  };

  new MutationObserver(apply).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  apply();
})();
