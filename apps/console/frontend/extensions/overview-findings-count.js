// "확인된 취약점" on the Overview must be the number /findings lists. In the Run-based layout the page counts Runs that reached their goal under
// that label, so a Run whose findings were accepted but whose goal was not marked reached showed 0 here and 1 on the Findings page. The tile
// takes the same endpoint and the same rule the page uses in its Findings layout: findings (a CWE in an environment) with before.reached > 0.
(() => {
  "use strict";
  const MARK = "data-tp-overview-findings";
  let count = null;

  const nativeFetch = window.fetch;
  window.fetch = (input, init) => {
    const request = nativeFetch(input, init);
    try {
      const url = String(input instanceof Request ? input.url : input);
      if (/\/api\/environments\/__all__\/findings(\?|$)/.test(url)) {
        request.then((response) => response.clone().json()).then((data) => {
          count = (data.findings || []).filter((f) => (f.before?.reached || 0) > 0).length;
          schedule();
        }).catch(() => {});
      }
    } catch { /* the page's own request is untouched */ }
    return request;
  };

  const apply = () => {
    if (location.pathname !== "/" || count === null) return;
    let label = null;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node && !label; node = walker.nextNode()) if (node.nodeValue.trim() === "확인된 취약점") label = node.parentElement;
    const card = label?.closest(".rounded-lg");
    if (!card) return;
    const value = card.querySelector("span.text-3xl");
    if (value && value.textContent !== String(count)) value.textContent = String(count);
    const footer = card.querySelector("span.mt-auto");
    if (footer && count > 0 && /확인된 취약점이 없습니다|^\s*$/.test(footer.textContent)) footer.textContent = "취약점 목록과 같은 기준 · CWE 단위";
    if (!card.hasAttribute(MARK)) card.setAttribute(MARK, "");
  };

  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; apply(); });
  }
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true, characterData: true });
  apply();
})();
