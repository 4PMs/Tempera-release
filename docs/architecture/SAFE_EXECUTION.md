# Safe execution contract

The product exposes `POST /api/runs/batch` as the Console execution contract.
In archive mode, batch submissions return HTTP 409. The packaged image
also rejects submissions when a Coordinator is configured for evidence reads.
For Coordinator-owned runs, the lifecycle belongs to the external services.
The Coordinator creates the Gateway observer session, starts the Target
lifecycle, dispatches the Attacker Controller, and supplies the Agent Runtime's
live status and evidence back to the Console.

When no Coordinator URL is configured, the health endpoint reports
`execution_mode: "archive"`. Historical simulations remain identifiable in
their archived metadata and reports.
The Coordinator mode returns `execution_mode: "coordinator"` and the Console
proxies status polling, stop requests, lifecycle logs and the Coordinator SSE
stream at `/api/runs/{run_id}/stream`.
