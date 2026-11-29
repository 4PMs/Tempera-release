(() => {
  "use strict";
  document.addEventListener("click", (event) => {
    const item = event.target instanceof Element ? event.target.closest("[role='option'], [data-slot='command-item']") : null;
    if (!item || item.textContent?.replace(/\s+/g, " ").trim() !== "모든 환경 보기") return;
    try {
      localStorage.setItem("tempera-environment", "__all__");
      localStorage.removeItem("tempera-target-environment");
    } catch {}
    setTimeout(() => window.location.reload(), 0);
  });
})();
