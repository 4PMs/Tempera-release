// The RoE template filter bar had two different "filter toggle" looks side by
// side (bordered pills for industry, a recessed track for template kind), and
// wrapped across two or three lines in the narrow column this page actually
// has room for. This makes the industry pills match the kind control exactly,
// drops the redundant "n개" count, and keeps the whole bar on one line,
// scrolling sideways instead of wrapping if it ever has to.
(() => {
  "use strict";
  const SEARCH_PLACEHOLDER = "이름, 업종";
  const TRACK = "inline-flex max-w-full shrink-0 items-center gap-0.5 rounded-lg bg-secondary p-0.5";
  const BTN_BASE = "inline-flex h-6 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md border-0 px-2 text-xs font-medium shadow-none outline-none transition-colors focus-visible:ring-1 focus-visible:ring-ring";
  const BTN_ACTIVE = "bg-background text-foreground shadow-sm";
  const BTN_INACTIVE = "bg-transparent text-muted-foreground hover:text-foreground";

  const setClass = (el, value) => { if (el.className !== value) el.className = value; };

  const restyleIndustryGroup = (group) => {
    setClass(group, TRACK);
    for (const button of group.querySelectorAll("button")) {
      const active = button.getAttribute("aria-pressed") === "true";
      setClass(button, `${BTN_BASE} ${active ? BTN_ACTIVE : BTN_INACTIVE}`);
    }
  };

  // Undo an earlier version of this patch, which wrapped everything but the
  // trailing cluster in its own div: flatten the toolbar back to its real,
  // original children before laying it out fresh.
  const unwrap = (toolbar) => {
    const left = toolbar.querySelector(":scope > [data-tempera-filters]");
    if (!left) return;
    while (left.firstChild) toolbar.insertBefore(left.firstChild, left);
    left.remove();
  };

  const apply = () => {
    const input = document.querySelector(`input[placeholder="${SEARCH_PLACEHOLDER}"]`);
    const toolbar = input && input.closest(".relative.w-full") && input.closest(".relative.w-full").parentElement;
    if (!toolbar) return;
    unwrap(toolbar);
    setClass(toolbar, "flex flex-nowrap items-center gap-2 overflow-x-auto");
    const actions = toolbar.querySelector(":scope > span.ml-auto");
    if (actions) {
      setClass(actions, "ml-auto flex shrink-0 items-center gap-2");
      const count = actions.querySelector('[role="status"]');
      if (count) count.hidden = true;
    }
    const industryGroup = toolbar.querySelector('[role="group"][aria-label="업종"]');
    if (industryGroup) restyleIndustryGroup(industryGroup);
  };

  new MutationObserver(apply).observe(document.documentElement, {
    childList: true, subtree: true, attributes: true, attributeFilter: ["class", "aria-pressed"],
  });
  apply();
})();
