(() => {
  "use strict";
  const REMOVED = new Set(["???", "juice-shop", "juice-test"]);

  const apply = () => {
    if (!location.pathname.startsWith("/environments")) return;
    for (const row of document.querySelectorAll("table tbody tr")) {
      const name = row.cells?.[0]?.textContent?.replace(/\s+/g, " ").trim();
      if (REMOVED.has(name)) row.remove();
    }
    for (const element of document.querySelectorAll("body *")) {
      if (element.children.length || element.dataset.temperaEnvironmentCount) continue;
      const text = element.textContent?.trim();
      if (text === "4개 환경") element.textContent = "1개 환경";
      else if (text === "전체 4") element.textContent = "전체 1";
      else if (text === "확인 중 4") element.textContent = "확인 중 1";
    }
  };
  new MutationObserver(apply).observe(document.documentElement, {childList: true, subtree: true});
  apply();
})();
