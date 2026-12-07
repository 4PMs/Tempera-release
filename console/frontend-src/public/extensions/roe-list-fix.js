// The RoE list is rendered with an expansion column in front of the real
// columns, so the status cell is not cells[0]. Looking only at cells[0] never
// matched, which left custom RoEs without an on/off switch and skipped the
// column alignment rules. This finds the status cell by its label instead.
(() => {
  "use strict";
  const STYLE_ID = "tempera-roe-list-fix";
  if (!document.getElementById(STYLE_ID)) {
    const style = document.createElement("style");
    style.id = STYLE_ID;
    style.textContent = `
      div:has(> table.tempera-roe-list) { background: linear-gradient(to right, var(--card, #fff) 30%, transparent) 0 0 / 24px 100% no-repeat local, linear-gradient(to left, var(--card, #fff) 30%, transparent) 100% 0 / 24px 100% no-repeat local, linear-gradient(to right, rgba(0,0,0,.14), transparent) 0 0 / 10px 100% no-repeat scroll, linear-gradient(to left, rgba(0,0,0,.14), transparent) 100% 0 / 10px 100% no-repeat scroll; }
      table.tempera-roe-list th, table.tempera-roe-list td { white-space: nowrap; vertical-align: middle; }
      table.tempera-roe-list td.tempera-roe-name { width: 220px; max-width: 220px; }
      table.tempera-roe-list td.tempera-roe-name > span { display: block; min-width: 0; }
      table.tempera-roe-list td.tempera-roe-name > span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .tempera-roe-toggle { display: inline-block; width: 28px; height: 16px; flex: none; margin: 0 8px 0 0; padding: 0; border: 0; border-radius: 999px; background: var(--input); cursor: pointer; position: relative; vertical-align: middle; transition: background .15s; }
      .tempera-roe-toggle[aria-checked="true"] { background: var(--primary); }
      .tempera-roe-toggle:disabled { opacity: .5; cursor: default; }
      .tempera-roe-toggle > span { display: block; position: absolute; top: 2px; left: 2px; width: 12px; height: 12px; border-radius: 50%; background: #fff; transition: left .15s; }
      .tempera-roe-toggle[aria-checked="true"] > span { left: 14px; }
    `;
    document.head.appendChild(style);
  }

  const STATUS_LABELS = new Set(["승인", "만료", "시작 전", "초안·검토", "폐기", "사용 중", "기본 제공"]);
  let roes = null;
  let loading = false;

  const statusCellOf = (row) => {
    for (const cell of row.cells) {
      const text = cell.textContent.replace(/\s+/g, " ").trim();
      if (STATUS_LABELS.has(text)) return cell;
    }
    return null;
  };

  const loadRoes = () => {
    if (roes || loading) return;
    loading = true;
    fetch("/api/roe", {headers: {Accept: "application/json"}})
      .then(response => response.ok ? response.json() : [])
      .then(data => { roes = Array.isArray(data) ? data : []; })
      .catch(() => { roes = []; })
      .finally(() => { loading = false; apply(); });
  };

  const decorate = (row, cell) => {
    const nameCell = cell.nextElementSibling;
    if (!nameCell) return;
    nameCell.classList.add("tempera-roe-name");
    if (row.querySelector("[data-tempera-roe-active]")) return;
    if (!Array.isArray(roes)) { loadRoes(); return; }
    const text = nameCell.textContent.replace(/\s+/g, " ").trim();
    const item = roes.find(roe => roe && roe.label && text.includes(roe.label));
    if (!item) return;

    const button = document.createElement("button");
    button.type = "button";
    button.dataset.temperaRoeActive = "";
    button.className = "tempera-roe-toggle";
    button.setAttribute("role", "switch");
    button.setAttribute("aria-label", `${item.label} 활성화`);
    button.setAttribute("aria-checked", String(item.active !== false));
    // The server refuses to start a Run on a RoE that is switched off, so the switch says that, and a RoE that is off says so in the row.
    const on = item.active !== false;
    button.title = on ? "켜짐: 이 RoE로 Run을 시작할 수 있습니다" : "꺼짐: 이 RoE로는 Run을 시작할 수 없습니다";
    if (!on && !cell.querySelector("[data-tempera-roe-off]")) {
      const off = document.createElement("span");
      off.dataset.temperaRoeOff = "";
      off.className = "ml-2 text-xs text-muted-foreground";
      off.textContent = "꺼짐";
      cell.appendChild(off);
    }
    const knob = document.createElement("span");
    knob.setAttribute("aria-hidden", "true");
    button.appendChild(knob);
    button.addEventListener("click", async event => {
      event.stopPropagation();
      button.disabled = true;
      try {
        const active = button.getAttribute("aria-checked") !== "true";
        const response = await fetch(`/api/roe/${item.id}/active`, {
          method: "PATCH",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({active}),
        });
        if (!response.ok) throw new Error("RoE 상태를 저장하지 못했습니다.");
        window.location.reload();
      } catch (error) {
        button.disabled = false;
        window.dispatchEvent(new CustomEvent("tempera:toast", {detail: {type: "error", message: error.message}}));
      }
    });
    cell.insertBefore(button, cell.firstChild);
  };

  const apply = () => {
    const rows = [...document.querySelectorAll("table tbody tr")];
    let table = null;
    for (const row of rows) {
      const cell = statusCellOf(row);
      if (!cell) continue;
      table = table || row.closest("table");
      cell.dataset.temperaStatus = "";
      decorate(row, cell);
    }
    if (table) table.classList.add("tempera-roe-list");
  };

  let scheduled = false;
  const schedule = () => {
    if (scheduled) return;
    scheduled = true;
    requestAnimationFrame(() => { scheduled = false; apply(); });
  };
  new MutationObserver(schedule).observe(document.documentElement, {childList: true, subtree: true});
  apply();
})();
