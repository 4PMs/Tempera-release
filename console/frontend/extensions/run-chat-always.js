// Keep the existing Run detail composer visible after the live feed has ended.
// This augments the existing screen; it does not create a second chat page.
(() => {
  "use strict";

  const idFromPath = () => {
    const match = location.pathname.match(/^\/runs\/([^/]+)\/live/);
    return match ? decodeURIComponent(match[1]) : "";
  };

  const isTerminal = (value) => [
    "completed", "failed", "partial", "stopped", "invalid", "interrupted", "cancelled", "canceled", "error",
  ].includes(String(value || "").toLowerCase());

  const getStatus = async (runId) => {
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}`, { cache: "no-store" });
      if (!response.ok) return "";
      const payload = await response.json();
      return payload?.status || payload?.state || payload?.execution?.status || "";
    } catch {
      return "";
    }
  };

  const mount = async () => {
    const runId = idFromPath();
    if (!runId || runId.startsWith("ui-")) return;
    if (document.querySelector("form[data-tempera-run-chat]") || document.querySelector("textarea[aria-label='에이전트에게 추가 지시']")) return;

    const host = document.querySelector("main.run-detail-scroll") || document.querySelector("main");
    if (!host) return;
    if (host.dataset.temperaChatPending === runId) return;
    host.dataset.temperaChatPending = runId;
    const terminal = isTerminal(await getStatus(runId));
    if (document.querySelector("form[data-tempera-run-chat]")) return;

    const form = document.createElement("form");
    form.dataset.temperaRunChat = "true";
    form.setAttribute("aria-label", "Run 채팅");
    form.innerHTML = `
      <div data-chat-shell>
        <textarea data-chat-input rows="1" maxlength="4000" aria-label="에이전트에게 추가 지시"
          placeholder="${terminal ? "이 Run은 종료되었습니다. 새 Run에서 지시를 보내세요" : "에이전트에게 지시"}"></textarea>
        <div data-chat-footer>
          <span data-chat-status>${terminal ? "종료된 Run · 기록 보기" : "에이전트에게 지시"}</span>
          <button type="submit" aria-label="지시 보내기" ${terminal ? "disabled" : ""}>↑</button>
        </div>
      </div>`;

    Object.assign(form.style, {
      position: "sticky", bottom: "0", zIndex: "5", margin: "0 16px 16px",
      paddingTop: "8px", background: "linear-gradient(transparent, var(--background) 10px, var(--background))",
    });
    const shell = form.querySelector("[data-chat-shell]");
    Object.assign(shell.style, {
      border: "1px solid var(--input, hsl(var(--border)))", borderRadius: "10px",
      background: "var(--background)", boxShadow: "0 2px 10px rgba(0,0,0,.06)", overflow: "hidden",
    });
    const input = form.querySelector("[data-chat-input]");
    Object.assign(input.style, {
      display: "block", width: "100%", minHeight: "44px", maxHeight: "128px", resize: "vertical",
      border: "0", outline: "0", background: "transparent", padding: "12px 16px", color: "var(--foreground)",
      font: "inherit", boxSizing: "border-box",
    });
    const footer = form.querySelector("[data-chat-footer]");
    Object.assign(footer.style, { display: "flex", alignItems: "center", gap: "8px", padding: "0 10px 10px 16px", color: "var(--muted-foreground)", fontSize: "12px" });
    const button = form.querySelector("button");
    Object.assign(button.style, { marginLeft: "auto", width: "32px", height: "32px", border: "0", borderRadius: "8px", background: "var(--primary)", color: "var(--primary-foreground)", fontSize: "18px", cursor: "pointer" });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const content = input.value.trim();
      if (!content || button.disabled) return;
      button.disabled = true;
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/prompts`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content }),
        });
        if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `전송 실패 (${response.status})`);
        input.value = "";
        footer.querySelector("[data-chat-status]").textContent = "지시를 전송했습니다";
      } catch (error) {
        footer.querySelector("[data-chat-status]").textContent = error.message || "지시를 전송하지 못했습니다";
      } finally {
        if (!terminal) button.disabled = false;
      }
    });

    host.appendChild(form);
  };

  const tick = () => void mount();
  new MutationObserver(tick).observe(document.body, { childList: true, subtree: true });
  tick();
})();
