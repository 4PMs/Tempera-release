# 운영자 제어 권한

The Windows launcher creates a fresh one-time control token, passes it to the Console, and opens `/start?control=<token>`. The Console exchanges it once for an HttpOnly, SameSite=Strict session cookie.

The downloaded local single-user installation defaults to `TEMPERA_CONTROL_GATE=off`, so a new operator can open `/start` and use the Console without a token. Deployments that explicitly set `TEMPERA_CONTROL_GATE=on` require the launcher session for non-read-only `/api` requests and fail closed with `403`. Same-origin checks remain enforced. RoE/Impact policy, Gateway evidence, and human-only approvals remain separate controls.

The token is removed from the Console environment after startup and is never written to files or reports. The development-only `TEMPERA_CONTROL_GATE=off` switch is not used for this verification.
