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
      item.classList.add(
        "group", "flex", "w-full", "max-w-[92%]", "flex-col", "gap-2",
        ...(isUser ? ["is-user", "ml-auto", "justify-end"] : ["is-assistant"]),
      );
      const message = document.createElement("div");
      // Match the existing chat Message and MessageContent components in the main app bundle.
      message.className = [
        "flex", "w-fit", "min-w-0", "max-w-full", "flex-col", "gap-2", "overflow-hidden", "text-sm",
        "group-[.is-user]:ml-auto", "group-[.is-user]:rounded-lg", "group-[.is-user]:rounded-br-md",
        "group-[.is-user]:bg-primary", "group-[.is-user]:px-3.5", "group-[.is-user]:py-2.5",
        "group-[.is-user]:text-primary-foreground", "group-[.is-assistant]:text-foreground",
        "whitespace-pre-wrap", "break-words",
      ].join(" ");
      message.textContent = event.content;
      item.appendChild(message);
      payload.hidden = true;
    });
  };

  new MutationObserver(render).observe(document.body, { childList: true, subtree: true });
  render();
})();
