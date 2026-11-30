(() => {
  "use strict";
  const STYLE_ID = "tempera-roe-list-fix";
  const style = document.createElement("style");
  style.id = STYLE_ID;
  style.textContent = `
    table.tempera-roe-list { min-width: 1120px; }
    table.tempera-roe-list th, table.tempera-roe-list td { white-space: nowrap; }
    table.tempera-roe-list td:nth-child(2) { min-width: 330px; white-space: normal; }
  `;
  document.head.appendChild(style);

  const apply = async () => {
    const rows = [...document.querySelectorAll("table tbody tr")]
      .filter(row => row.cells[0]?.textContent?.includes("승인"));
    if (!rows.length) return;
    rows[0].closest("table")?.classList.add("tempera-roe-list");
    let roes = [];
    try {
      const response = await fetch("/api/roe");
      if (!response.ok) return;
      roes = await response.json();
    } catch { return; }
    for (const row of rows) {
      if (row.querySelector("[data-tempera-roe-active]") || row.cells.length === 0) continue;
      const label = row.cells[1]?.textContent?.replace(/\s+/g, " ").trim() || "";
      const item = roes.find(roe => label.includes(roe.label));
      if (!item) continue;
      const cell = row.cells[0];
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.temperaRoeActive = "";
      button.setAttribute("role", "switch");
      button.setAttribute("aria-label", `${item.label} 활성화`);
      button.setAttribute("aria-checked", String(item.active !== false));
      button.style.cssText = `width:28px;height:16px;border:0;border-radius:999px;padding:0;margin-right:8px;vertical-align:-3px;background:${item.active !== false ? "#8b5cf6" : "#d7dbe3"};cursor:pointer;position:relative`;
      const knob = document.createElement("span");
      knob.style.cssText = `display:block;width:12px;height:12px;border-radius:50%;background:#fff;position:absolute;top:2px;left:${item.active !== false ? "14px" : "2px"};transition:left .15s`;
      button.appendChild(knob);
      button.addEventListener("click", async event => {
        event.stopPropagation();
        button.disabled = true;
        try {
          const active = button.getAttribute("aria-checked") !== "true";
          const response = await fetch(`/api/roe/${item.id}/active`, {
            method: "PATCH", headers: {"Content-Type": "application/json"},
            body: JSON.stringify({active}),
          });
          if (!response.ok) throw new Error("RoE 상태를 저장하지 못했습니다.");
          window.location.reload();
        } catch (error) {
          button.disabled = false;
          window.dispatchEvent(new CustomEvent("tempera:toast", {detail: {type: "error", message: error.message}}));
        }
      });
      cell.replaceChildren(button, ...[...cell.childNodes].filter(node => node !== button));
    }
  };
  new MutationObserver(() => apply()).observe(document.documentElement, {childList: true, subtree: true});
  apply();
})();
