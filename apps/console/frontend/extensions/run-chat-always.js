// Keep the existing Run detail composer visible after the live feed has ended.
// This augments the existing screen; it does not create a second chat page.
(() => {
  "use strict";

  const runIdFromPath = () => {
    const match = location.pathname.match(/^\/runs\/([^/]+)\/live/);
    return match ? decodeURIComponent(match[1]) : "";
  };

  const terminal = (status) => [
    "completed", "failed", "partial", "stopped", "invalid", "interrupted", "cancelled", "canceled", "error",
  ].includes(String(status || "").toLowerCase());

  const statusOf = async (runId) => {
    try {
      const response = await fetch(`/api/runs/${encodeURIComponent(runId)}`, { cache: "no-store" });
      if (!response.ok) return "";
      const run = await response.json();
      return run?.status || run?.state || run?.execution?.status || "";
    } catch {
      return "";
    }
  };

  const mount = async () => {
    const runId = runIdFromPath();
    if (!runId || runId.startsWith("ui-")) return;
    if (document.querySelector("form[data-tempera-run-chat]")) return;
    if (document.querySelector("textarea[aria-label='에이전트에게 추가 지시']")) return;

    const host = document.querySelector('section[aria-label="진행"]')
      || document.querySelector("main.run-detail-scroll")
      || document.querySelector("main");
    if (!host || host.dataset.temperaChatPending === runId) return;
    host.dataset.temperaChatPending = runId;
    const isEnded = terminal(await statusOf(runId));
    if (document.querySelector("form[data-tempera-run-chat]")) return;

    // Same structure and utility classes as LiveRunPage's existing composer.
    const form = document.createElement("form");
    form.dataset.temperaRunChat = "true";
    form.className = "shrink-0 min-w-0 max-w-full box-border px-4 pb-4";
    form.setAttribute("aria-label", "Run 채팅");
    form.innerHTML = `
      <div class="rounded-lg border border-input bg-background transition-colors focus-within:border-ring">
        <textarea data-chat-input rows="1" maxlength="4000" aria-label="에이전트에게 추가 지시"
          placeholder="${isEnded ? "종료된 Run에 후속 지시를 보내면 이어서 실행합니다" : "에이전트에게 지시"}"
          class="block max-h-32 min-h-11 w-full resize-none border-0 bg-transparent px-4 py-3 text-sm leading-5 text-foreground shadow-none outline-none ring-0 focus:border-0 focus:shadow-none focus:outline-none focus:ring-0 placeholder:text-muted-foreground"></textarea>
        <div class="flex items-center gap-2 px-3 pb-2.5">
          <span data-chat-status class="text-xs text-muted-foreground">${isEnded ? "" : "에이전트에게 지시"}</span>
          <button type="submit" aria-label="지시 보내기" title="지시 보내기 (Enter)"
            class="ml-auto grid size-8 place-items-center rounded-lg border-0 bg-primary text-primary-foreground shadow-none transition-colors hover:bg-primary/90 disabled:pointer-events-none disabled:bg-muted disabled:text-muted-foreground">
            <svg aria-hidden="true" class="size-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 7-7 7 7"/><path d="M12 19V5"/></svg>
          </button>
        </div>
      </div>`;

    const input = form.querySelector("[data-chat-input]");
    const button = form.querySelector("button");
    const status = form.querySelector("[data-chat-status]");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const content = input.value.trim();
      if (!content || button.disabled) return;
      button.disabled = true;
      try {
        const response = await fetch(`/api/runs/${encodeURIComponent(runId)}/prompts`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content }),
        });
        if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `전송 실패 (${response.status})`);
        input.value = "";
        status.textContent = "지시를 전송했습니다";
        window.setTimeout(() => window.location.reload(), 250);
      } catch (error) {
        status.textContent = error.message || "지시를 전송하지 못했습니다";
        button.disabled = false;
      }
    });
    host.appendChild(form);
  };

  new MutationObserver(() => void mount()).observe(document.body, { childList: true, subtree: true });
  void mount();
})();
