(() => {
  const rootSelector = '[data-dashboard-recent-event-list]';
  let labelsPromise;

  const loadLabels = () => {
    if (!labelsPromise) {
      labelsPromise = Promise.all([
        fetch('/api/runs?limit=200', { cache: 'no-store' }).then((r) => r.json()),
        fetch('/api/run-labels', { cache: 'no-store' }).then((r) => r.json()),
      ]).then(([runs, payload]) => {
        const labels = payload?.labels || {};
        return (Array.isArray(runs) ? runs : [])
          .filter((run) => run && !String(run.run_id || '').startsWith('ui-'))
          .sort((a, b) => String(b.started_at || '').localeCompare(String(a.started_at || '')))
          .map((run) => ({
            run,
            label: labels[run.run_id]?.label || run.initial_instruction || run.scenario || run.environment || run.run_id,
          }));
      }).catch(() => []);
    }
    return labelsPromise;
  };

  const apply = async () => {
    const root = document.querySelector(rootSelector);
    if (!root) return;
    const rows = [...root.querySelectorAll('li button')];
    if (!rows.length) return;
    const entries = await loadLabels();
    rows.forEach((row, index) => {
      const code = row.querySelector('code');
      if (!code || code.textContent.trim()) return;
      const label = entries[index]?.label;
      if (label) {
        code.textContent = label;
        code.title = label;
      }
    });
  };

  const observer = new MutationObserver(() => apply());
  observer.observe(document.body, { childList: true, subtree: true });
  apply();
})();
