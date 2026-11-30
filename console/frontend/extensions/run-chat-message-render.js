// Render user instructions from the existing agent event stream as chat messages.
(() => {
  "use strict";

  const render = () => {
    document.querySelectorAll('details[class~="group/event"]').forEach((item) => {
      if (item.dataset.userMessageRendered === "true") return;
      const payload = item.querySelector("pre");
      const summary = item.querySelector(":scope > summary");
      if (!payload || !summary) return;
      let event;
      try { event = JSON.parse(payload.textContent); } catch { return; }
      if (event?.event !== "message" || typeof event.content !== "string" || !event.content.trim()) return;

      item.dataset.userMessageRendered = "true";
      item.open = true;
      const time = summary.querySelector("time")?.textContent || "";
      const isUser = event.role === "user";
      const agentName = event.role === "planner" ? "Auto" : event.agent_group || "Agent";
      summary.textContent = `${isUser ? "You" : agentName} · ${time}`;
      if (isUser) item.classList.add("ml-auto");
      const message = document.createElement("p");
      message.className = isUser
        ? "ml-5 mt-1.5 max-w-3xl whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-primary px-3.5 py-2.5 text-sm text-primary-foreground"
        : "ml-5 mt-1.5 max-w-3xl whitespace-pre-wrap break-words rounded-2xl border border-border bg-muted px-3.5 py-2.5 text-sm text-foreground";
      message.textContent = event.content;
      item.appendChild(message);
      payload.hidden = true;
    });
  };

  new MutationObserver(render).observe(document.body, { childList: true, subtree: true });
  render();
})();
