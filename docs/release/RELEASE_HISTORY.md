# `20261202.x` Release Chain — History

Four builds were cut in one day as blockers were found and fixed. **`20261202.4-rc2`
is current** — read [`release-20261202.4.md`](release-20261202.4.md) for the live
release report. This page is just the chain summary; `.2` and `.3` are preserved
verbatim under [`archive/`](archive/) for exact wording/tables.

| Build | Status | What changed from the previous build |
|---|---|---|
| `20261202.1-steer` | **Superseded, do not ship.** | Carried an operator-password login. |
| `20261202.2-steer` | Superseded by `.3`/`.4`. Archived: [`archive/release-20261202.2.md`](archive/release-20261202.2.md) | Login removed entirely. Fixed: two workers racing for the oldest pending approval (both buttons went dead), Console crashing on startup when a Gateway session was already open, a stuck Gateway session blocking new Runs (500 instead of a 409 message), a paused Run's Stop not releasing its Gateway slot, an expired approval colliding with a re-requested one, Recon missing from the shipped image. **Known blockers at this point:** no clean-Windows-PC install test yet, EXE not code-signed, frontend source unavailable on this machine so several new UI elements (instruction-status badge, "human-only approval" label, Coverage/verification panels) were confirmed via API/report only, not rendered. |
| `20261202.3-rc1` | Superseded by `.4`. Archived: [`archive/release-20261202.3.md`](archive/release-20261202.3.md) | First RC. Verified the EXE is self-contained (single `release.zip` with the image tar, compose, scripts — no registry, no GHCR/Docker Hub dependency) and reproducible across machines by cache-busting. Added: operator-token protection so the Agent can't read the launcher token, Impact-policy RoE selection on new Runs (previously silently ignored), Live Run summary panel, Korean-localized Run screen, Findings independent-verification column/panel. **New bug found after cutting this RC:** the new-Run RoE-RS/"apply this RoE" panels rendered above the app header, pushed the form down — fixed in `.4`. |
| `20261202.4-rc2` | **Current.** [`release-20261202.4.md`](release-20261202.4.md) | Fixes the `.3` panel-layering bug (page-render race before `<main>` existed) plus a page-by-page browser pass: independent-verification panel alignment, a misleading "no evidence recorded" message, an overlapping "Details" button, English labels left untranslated. Full regression: 626 passed / 9 skipped / 0 failed. Still not done: clean-Windows-PC install, and everything that needs a real DeepSeek Run (Live summary during an actual Run, Pause/Resume/Stop, Steer effects, approval-card buttons, Impact-policy enforcement, independent Gateway verification of a new Finding) — see the `.4` report's "확인하지 못한 것" section. |

## Standing blockers as of `.4` (not yet resolved by any build in this chain)

- No clean Windows PC (no Docker/WSL preinstalled) has run the installer end to end.
- The installer EXE is not code-signed — SmartScreen will warn.
- No login: anything that can reach `127.0.0.1` on the install PC can start/approve/stop
  Runs; this is accepted only for single-user-PC installs (see
  [`../guides/operator-control.md`](../guides/operator-control.md)).
- A GET with no risk signal that mutates server state (the `jobs/nightly`-shaped case)
  can't be blocked before the request is made — needs a customer-side `business_paths`
  policy entry.
