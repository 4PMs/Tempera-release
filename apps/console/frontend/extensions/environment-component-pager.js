// "환경 구성 편집" lists every component of an environment in one column (75 rows for a typical Run's findings). Show it
// PAGE_SIZE rows at a time with a pager underneath, so nobody has to scroll past the whole list.
(() => {
  "use strict";
  const PAGE_SIZE = 20;
  const HEADING = "환경 구성 편집";
  const PAGER_ID = "tp-component-pager";
  const STYLE_ID = "tp-component-pager-style";

  let list = null;
  let page = 0;
  let observer = null;
  let applying = false;

  const injectStyle = () => {
    if (document.getElementById(STYLE_ID)) return;
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
#${PAGER_ID}{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin-top:12px;font-size:12px;color:var(--muted-foreground)}
#${PAGER_ID} .tp-pg-nav{display:flex;flex-wrap:wrap;align-items:center;gap:4px}
#${PAGER_ID} button{min-width:30px;height:30px;padding:0 8px;border:1px solid var(--border);border-radius:8px;background:var(--background);color:var(--foreground);font:inherit;font-size:12px;cursor:pointer}
#${PAGER_ID} button:hover:not(:disabled){background:var(--accent)}
#${PAGER_ID} button:disabled{opacity:.45;cursor:not-allowed}
#${PAGER_ID} button[aria-current="page"]{background:var(--primary);border-color:var(--primary);color:var(--primary-foreground)}
#${PAGER_ID} button:focus-visible{outline:2px solid var(--ring);outline-offset:2px}`;
    document.head.appendChild(style);
  };

  // The list is the heading's section's tallest column of sibling rows.
  const findList = () => {
    const heading = [...document.querySelectorAll("h3")].find((node) => node.textContent.trim() === HEADING);
    const section = heading?.closest("section");
    if (!section) return null;
    let best = null;
    for (const node of section.querySelectorAll("div.space-y-2")) {
      if (!best || node.children.length > best.children.length) best = node;
    }
    return best;
  };

  const pageCount = () => Math.max(1, Math.ceil(list.children.length / PAGE_SIZE));

  const go = (next) => {
    page = Math.min(Math.max(next, 0), pageCount() - 1);
    render();
    list.scrollIntoView?.({ block: "nearest" });
  };

  const pagerNumbers = (total) => {
    // 1 … 4 5 6 … 12, never more than 7 buttons.
    if (total <= 7) return Array.from({ length: total }, (_, index) => index);
    const keep = new Set([0, total - 1, page - 1, page, page + 1]);
    const numbers = [...keep].filter((value) => value >= 0 && value < total).sort((a, b) => a - b);
    const out = [];
    for (const value of numbers) {
      if (out.length && value - out[out.length - 1] > 1) out.push(-1);
      out.push(value);
    }
    return out;
  };

  const renderPager = (total) => {
    let pager = document.getElementById(PAGER_ID);
    if (total <= PAGE_SIZE) { pager?.remove(); return; }
    if (!pager) {
      pager = document.createElement("nav");
      pager.id = PAGER_ID;
      pager.setAttribute("aria-label", "구성 요소 페이지");
    }
    if (pager.previousElementSibling !== list) list.after(pager);
    const pages = pageCount();
    const from = page * PAGE_SIZE + 1;
    const to = Math.min(total, (page + 1) * PAGE_SIZE);
    pager.replaceChildren();
    const summary = document.createElement("span");
    summary.textContent = `${from}–${to} / ${total}`;
    const nav = document.createElement("div");
    nav.className = "tp-pg-nav";
    const button = (label, onClick, { disabled = false, current = false, aria } = {}) => {
      const node = document.createElement("button");
      node.type = "button";
      node.textContent = label;
      node.disabled = disabled;
      if (aria) node.setAttribute("aria-label", aria);
      if (current) node.setAttribute("aria-current", "page");
      node.addEventListener("click", onClick);
      return node;
    };
    nav.appendChild(button("이전", () => go(page - 1), { disabled: page === 0 }));
    for (const value of pagerNumbers(pages)) {
      if (value < 0) {
        const gap = document.createElement("span");
        gap.textContent = "…";
        nav.appendChild(gap);
      } else {
        nav.appendChild(button(String(value + 1), () => go(value), { current: value === page, aria: `${value + 1}페이지` }));
      }
    }
    nav.appendChild(button("다음", () => go(page + 1), { disabled: page >= pages - 1 }));
    pager.append(summary, nav);
  };

  const render = () => {
    if (!list || !list.isConnected) return;
    applying = true;
    try {
      page = Math.min(page, pageCount() - 1);
      const start = page * PAGE_SIZE;
      const end = start + PAGE_SIZE;
      [...list.children].forEach((row, index) => {
        const hidden = index < start || index >= end;
        if (hidden !== (row.style.display === "none")) row.style.display = hidden ? "none" : "";
      });
      renderPager(list.children.length);
    } finally {
      applying = false;
    }
  };

  const watch = (next) => {
    if (next === list) return;
    observer?.disconnect();
    list = next;
    page = 0;
    if (!list) { document.getElementById(PAGER_ID)?.remove(); return; }
    // Rows are added, removed or reordered by the app (filter tabs, add/edit/delete): re-slice when that happens.
    observer = new MutationObserver(() => { if (!applying) render(); });
    observer.observe(list, { childList: true });
    render();
  };

  const tick = () => { if (!applying) watch(findList()); };

  injectStyle();
  tick();
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
})();
