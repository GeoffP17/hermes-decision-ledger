# Decision Ledger 0.4.0 — approval ledger

Repositioning release: same confirmation boundary, modern Hermes surfaces,
cross-platform console, tamper-evident event history. The model still cannot
approve; slash mutations are still refused; the board is still read-only.

## Added

- **Confirmation console as `hermes decision-ledger`** via
  `ctx.register_cli_command` (foreground terminal only, no action arguments).
  Identical two-step flow: uncommitted preview, typed one-time review code,
  digest/state/source revalidation at confirm. Evidence-attached ("sourced")
  proposals are confirmable here because the in-process console can re-verify
  source evidence via `dispatch_tool`; the standalone console still refuses
  them and points here.
- **Desktop Decision Board** (`desktop/plugin.js`, Hermes Desktop Plugin SDK):
  read-only receipts pane over the existing GET-only backend. No approve
  button, no mutation endpoint; pending proposals display the console command.
- **Event hash chain.** Each operator event digest covers the previous chain
  head plus the event content. Reads (tool, slash, board API) verify and
  surface `ok` / `broken` (with first bad event) / `pre_chain` /
  `not_started`. Existing databases migrate in place: pre-0.4.0 events keep
  NULL digests, are marked pre-chain, and are anchored by the first new event
  — never rewritten. Partial edits, insertions, deletions and reordering are
  detected; wholesale same-user recomputation is not (documented, unchanged
  trust model).
- **Redacted slash reads; unconditional slash-mutation refusal.**
  `/decisions list|show` always return status, project, topic and token
  only, and every slash mutation verb is refused whatever routing labels
  the caller supplies. (Security correction, 2026-12-19: Codex reproduced
  a committed approval by injecting platform="cli", source=None labels
  into the handler; foreground-console exclusivity is now enforced in the
  handler, and the native choice-panel review path is removed.) Scope,
  conditions and evidence require the console or the authenticated board.
  Refused mutations are logged with surface labels only (never scope or
  token).
- **Source-evidence fail-closed.** Approval (including conditional and
  replacement) and condition attestation are refused while attached source
  evidence is changed, missing, or unavailable, or the resolved source
  session identity differs from the stored one (lineage rebind); reject/
  revoke remain available — including in the standalone console without a
  source reader — so withdrawal is never trapped by missing evidence.

## Changed

- Slash handler tolerates new host context kwargs; optional host APIs
  (`dispatch_tool`, system-prompt sections, CLI commands) are
  feature-detected, so older/partial hosts degrade instead of failing load.
- Lazy database creation: plugin load and read-only profile storage no longer
  fail at registration; the ledger file is created on first use. Existing
  data-directory and journal/WAL file permissions are tightened on use
  (POSIX). Explicit read transactions for list/show.
- Single database-path derivation: tool and board via
  `plugin_data_dir("decision-ledger")`; standalone console via `HERMES_HOME`
  with installed-layout fallback.
- Console stdio is reconfigured to UTF-8; a rendering/encoding failure after
  a committed confirm can no longer be reported as REFUSED.
- Standalone `operator_console.py` no longer crashes at import on Windows
  (import-time `os.getuid()` removed). Per-platform checks are documented in
  the console banner and README: POSIX keeps UID/DB-owner/foreground-TTY;
  Windows checks TTY and database reparse-point status under an explicitly
  documented same-user profile assumption. Installed-file integrity hashes
  are line-ending-normalized (CRLF checkouts verify) and cover the new
  modules; regeneration is `python3 scripts/regen_operator_hashes.py`.
- README/manifest repositioned as an approval ledger / approval receipts,
  with honest limits retained. Legacy dashboard board kept (shared GET-only
  backend; deprecated upstream host) alongside the Desktop pane.
- `requires_hermes` floor: `>=0.19`. Justification: the Desktop Plugin SDK landed in 0.19 and `register_cli_command` in 0.8; everything else is feature-detected with standalone-console/legacy-board fallbacks, so 0.22/0.23 hosts are not cut off. Developed against 1.0.7; pre-1.0 hosts are not host-verified for this release.
- Integration scripts updated for Hermes 1.x: `SessionDB` seeding guarded
  with explicit host-adaptation instructions; routing checks no longer treat
  hardcoded labels as proof of live routing.

## Known issues / not yet verified

- Windows console path implemented, **not host-verified** (no Windows host
  available). macOS POSIX path likewise not host-verified for 0.4.0.
- Live-host verification still required before catalog re-pin: gateway
  routing labels on Hermes 1.0.7, Desktop pane rendering, CLI subcommand
  reachability from gateway/model (must be unreachable), and
  `hermes plugins validate`. See `docs/VALIDATION.md`.
- Same-user database access can still bypass application checks; the hash
  chain detects partial tampering, it is not a signature or a gate.
