// A column of its own on /findings for what the independent verification says about each CWE, next to "상태" (the Console's own
// review status). Values come from the `verification` object the findings endpoint now returns per CWE; this adds no data of its own.
// A CWE nobody verified reads "검증 기록 없음" (not refuted, not a false positive, not a verdict); when no CWE has a record the column is not drawn.
(() => {
  "use strict";
  const MARK = "data-tp-verification";
  let byCwe = new Map();
  let loaded = false;

  const nativeFetch = window.fetch;
  window.fetch = (input, init) => {
    const request = nativeFetch(input, init);
    try {
      const url = String(input instanceof Request ? input.url : input);
      if (/\/api\/environments\/[^/]+\/findings(\?|$)/.test(url)) {
        request.then((response) => response.clone().json()).then((data) => {
          loaded = true;
          byCwe = new Map((data.findings || []).map((f) => [f.id, f.verification || null]));
          schedule();
        }).catch(() => {});
      }
    } catch { /* the page's own request is untouched */ }
    return request;
  };

  const LABEL = [["verified", "독립 검증됨"], ["inconclusive", "증적 부족"], ["refuted", "반박됨"], ["not_verified", "검증 안 됨"]];
  const NOTE = "Console의 검토 상태와 별개입니다. 증적 부족과 기록 없음은 취약점이 없다는 뜻이 아니고, 오탐이라는 뜻도 아닙니다.";

  const text = (v) => {
    if (v === undefined) return ["…", ""];
    if (!v) return ["검증 기록 없음", NOTE];
    if (!v.findings) return ["검증 기록 없음", `${v.runs}개 Run 중 ${v.with_results}개에 이 CWE의 검증 기록이 있습니다. ${NOTE}`];
    const parts = LABEL.filter(([key]) => v[key]).map(([key, label]) => `${label} ${v[key]}`);
    return [parts.join(" · "), `${v.runs}개 Run 기준. ${NOTE}`];
  };

  const apply = () => {
    if (location.pathname !== "/findings") return;
    const table = document.querySelector("table.expansion-focus-table");
    if (!table) return;
    const headRow = table.querySelector("thead tr");
    // Until the answer is in, and when no CWE has a verification record, the column would only repeat "검증 기록 없음" on every row: it is left out.
    if (!loaded || ![...byCwe.values()].some((v) => v && v.findings)) {
      table.querySelectorAll(`[${MARK}]`).forEach((node) => node.remove());
      table.querySelectorAll("td[data-tp-span]").forEach((node) => { node.removeAttribute("data-tp-span"); node.colSpan -= 1; });
      return;
    }
    const status = headRow && [...headRow.children].find((th) => th.textContent.trim() === "상태");
    if (!status) return;
    if (!headRow.querySelector(`[${MARK}]`)) {
      const th = status.cloneNode(false);
      th.setAttribute(MARK, "");
      th.textContent = "독립 검증";
      status.after(th);
    }
    for (const tr of table.querySelectorAll("tbody tr")) {
      const colspan = tr.querySelector("td[colspan]");
      if (colspan) {
        if (!colspan.hasAttribute("data-tp-span")) { colspan.setAttribute("data-tp-span", ""); colspan.colSpan += 1; }
        continue;
      }
      const cwe = /^CWE-\d+$/.exec(tr.querySelector("code")?.textContent.trim() || "")?.[0];
      if (!cwe) continue;
      const cells = [...tr.children];
      const after = cells[2];       // the status cell
      if (!after) continue;
      let cell = tr.querySelector(`[${MARK}]`);
      if (!cell) {
        cell = document.createElement("td");
        cell.setAttribute(MARK, "");
        cell.className = "h-9 px-3 py-1.5 align-middle text-sm text-muted-foreground";
        after.after(cell);
      }
      const [label, title] = text(byCwe.get(cwe));
      if (cell.textContent !== label) cell.textContent = label;
      if (cell.title !== title) cell.title = title;
    }
  };

  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; apply(); });
  }
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  apply();
})();
