# Safe execution contract

The product exposes `POST /api/runs/batch` as the Console execution contract.
When `TEMPERA_COORDINATOR_URL` is set, the request is sent to the Coordinator.
The Coordinator creates the Gateway observer session, starts the Target
lifecycle, dispatches the Attacker Controller, and supplies the Agent Runtime's
live status and evidence back to the Console.

When no Coordinator URL is configured, the response contains
`execution_mode: "simulation"`; that fallback is deliberately local-only and
does not open a socket, invoke a tool, start a container, or contact a target.
The Coordinator mode returns `execution_mode: "coordinator"` and the Console
proxies status polling, stop requests, lifecycle logs and the Coordinator SSE
stream at `/api/runs/{run_id}/stream`.
