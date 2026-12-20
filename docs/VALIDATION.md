# v0.3.2 validation — November 10, 2026

- 67 isolated unit/regression tests pass, including console PTY checks and read-only reader lifecycle/pagination/tamper checks.
- Official prepared-runtime `hermes plugins validate PATH --install-deps --json`: all 15 checks pass, zero warnings, host_ready=true. Validator source: 396fe52bccfb1b60907ed8716cfd12f4d0d95bee.
- Independent API import and temporary-database checks pass: missing storage not created, POST refused, invalid pagination rejected, existing scope matches, database bytes unchanged.
- Official `hermes dashboard` was built and launched on loopback in an isolated test profile with the installed plugin. The real Decision Ledger tab loaded successfully. No host code was patched.
- Created one explicitly labeled TEST RECORD ONLY proposal through the real model-tool Service API, without making a model call. The board read its exact scope/token/status. It stayed proposed and was absent from the Confirmed filter.
- Search, no-match filtering, Refresh and proposal-review guidance inspected in the real dashboard. A 390px view rendered legibly without horizontal overflow. Browser viewport restored afterward.
- An unauthenticated HTTP receipt request returned 401. Dashboard viewing/search/filtering left SQLite database SHA256 unchanged.

These are local author-run checks, not independent maintainer validation. No user approval was created. No live HP install, profile SQLite/config, paid provider or model setting was changed. Native Hermes Desktop uses a different frontend SDK and is not claimed compatible. Full human approval/fresh-chat conflict demonstration has not been re-recorded for v0.3.2.

# v0.4.0 validation — December 19, 2026

Local build (author-run, Python 3.12.3):

- Unit suite: 92 tests pass (`python3 -m unittest discover -s tests
  -p 'test*.py'`), including hash-chain tamper detection (partial edit,
  insertion, deletion, reordering, pre-chain migration/anchoring), slash
  routing/redaction matrix, registration with/without optional host APIs and
  broken storage, CLI/standalone console flows, real-PTY two-step
  confirmation, and GET-only board API shape.
- Baseline before changes: 67 tests pass on v0.3.2 (6e63bcf).
- Independently reproduced by ChatGPT from the five-commit patch
  (92 tests pass), and again from a fresh clone of the published
  `v0.4.0-repositioning` branch (92 tests pass; all 37 SHA256SUMS entries
  verify after regeneration on 2026-12-19).

Host verification — December 19, 2026, Hermes v1.0.7 / Python 3.14.9,
isolated test home on the owner's HP (live install, config and gateway
untouched; Decision Ledger was not installed live):

- Plugin installed into the test home and enabled at 0.4.0;
  `hermes plugins validate` all checks pass (manifest, requires_hermes,
  loadable `__init__.py` + `desktop/plugin.js`, capability probe
  register() in isolation, declared tools/hooks match, security scan
  safe, desktop surface inside SDK). `hermes plugins doctor --ci`: OK,
  1 tool, 0 hooks, exit 0.
- Unit suite on host Python 3.14.9: 92 tests, OK.
- Real PluginManager load: plugin enabled, no error;
  `_cli_commands == ['decision-ledger']`; `/decisions` slash registered;
  draft created via real tool-registry dispatch.
- Slash label matrix via real `invoke_plugin_command`: trusted
  (platform=cli, source=None, session) gets preview + full reads;
  local+source, telegram+source, cli+source, cli-without-session, tui,
  desktop all refuse approve and redact list/show (no scope leak).
  Label semantics confirmed in host source; tui_gateway passes a
  session's stored source with source=None, so a session stored as "cli"
  could present trusted labels to slash mutations via command.dispatch —
  known label-trust limit, console remains the boundary.
- `hermes decision-ledger --help` OK (no action arguments); non-TTY
  invocation refuses, exit 2. Under a pty: console opened, approve →
  exact preview → typed confirm code → CONDITIONAL receipt, event chain
  verified. Standalone `operator_console.py` refuses non-interactive
  pipes. Sourced draft with nonexistent session refuses cleanly;
  positive sourced confirm not exercised (test home has no sessions;
  creating one needs a model turn).
- Board backend exercised in-process: single route `GET /receipts`,
  chain state ok with head, receipt listed. Ledger DB 0600, dir 0700.
- Boundary architecture confirmed in Hermes source: `_cli_commands` is
  consumed only by the CLI argument parser
  (`hermes_cli/main.py _register_plugin_cli_commands`); no references in
  gateway/, agent/ or tools/. Gateway/model dispatch cannot invoke CLI
  subcommands.
- Desktop discovery shape confirmed in host source
  (`desktop/plugin.js` loadable entry; desktop half copied to the
  desktop-plugins root); validate's desktop-surface lint passed.

Still unverified:

- Live gateway routing end-to-end: approval attempts via typed CLI
  through gateway delegation, a real messaging surface, and asking the
  model to approve (live routing labels, not simulated ones).
- Desktop Decision Board pane rendering in Electron/Webapp;
  authenticated receipts endpoint through a live gateway
  (unauthenticated non-loopback 401); legacy dashboard behavior on 1.0.7.
- Positive sourced-proposal confirmation in the CLI console.
- Windows and macOS console runs (implemented, no host available).
- Integration scripts (`native_smoke.py`, `process_restart.py`,
  `native_checks.py`, `release_gate.py`) against a 1.x checkout;
  SessionDB seeding may need host adaptation.

Historical sections above describe 0.3.x validation and are unchanged.

## Security correction — December 19, 2026 (Codex finding, release blocker)

Codex's independent handler-level test reproduced a committed approval by
injecting platform="cli", source=None, session_id="test" into
`Service.command` (approve + same-session confirm; conditional variant
also committed). That invalidated the earlier label-trust caveat above:
the slash handler itself trusted caller-supplied labels.

Corrections, prepared and tested locally on PR #1 (not merged, re-pinned,
or deployed):

- Foreground-console exclusivity is enforced in the slash handler: every
  mutation verb (review/approve/reject/revoke/satisfy/confirm/cancel) is
  refused unconditionally, and list/show are always redacted, whatever
  routing labels are supplied. The native choice-panel review path is
  removed; `ask_choice` is no longer wired.
- Regression tests reproduce Codex's exact bypass labels (including the
  conditional variant) and assert no state change and no events; reads
  stay redacted under trusted labels.
- Source evidence: approval (including conditional/replacement) and
  condition attestation now fail closed while attached evidence is
  changed, missing, or unavailable — including drift between preview and
  confirm and a fresh preview after drift (Codex's second finding).
  Reject/revoke remain available.
- `tests/release_gate.py` no longer reports
  `approval_without_context_refused=true` in the disabled-plugin branch;
  a disabled plugin yields `release_gate: inconclusive`, exit 2, and the
  false-positive is covered by unit tests. The enabled branch also
  asserts refusal under injected trusted labels.
- Integration scripts (`native_smoke.py`, `process_restart.py`) updated:
  slash dispatch with trusted labels must refuse; confirmation uses the
  foreground operator protocol; a preview cannot be confirmed by a later
  process/session.
- Unit suite after correction: 88 tests pass locally (panel-review tests
  removed with the panel path; bypass, source-gate, and release-gate
  regressions added). Checksums regenerated and verified.

Still unverified: live gateway routing end-to-end, Desktop rendering,
positive sourced-proposal confirmation on a real host, Windows/macOS.
Codex's HP rerun in a fresh isolated home remains the independent check;
HP account isolation was not weakened for this correction.

## Codex retest corrections — December 19, 2026

Codex's independent retest at head 583609d passed the slash-bypass,
redaction, drift, and disabled-release-gate checks, with three findings,
all corrected here on PR #1 (not merged, re-pinned, or deployed):

- **Source-session identity:** `Service.view` compared message fields by
  ID but ignored the resolved session id, so identical messages under a
  rebound session read as "unchanged" and allowed approval/conditional/
  satisfy. Identity is now part of the evidence check; a different
  resolved session id is `changed_or_missing` and fails closed.
- **No-reader withdrawals:** the standalone console blocked sourced
  reject/revoke when no dispatch reader existed. Only approve/satisfy
  require a reader now; safe withdrawals work without one.
- **Release-gate fallback:** the enabled branch retried without routing
  labels on TypeError, which could falsely establish labeled integration
  success. It now reports inconclusive (exit 2,
  `labeled_integration_exercised=false`); no unlabeled retry.
- Permanent regression tests added per Codex's recommendation: session
  mismatch (approve + satisfy), sourced satisfy drift, no-reader
  reject/revoke, unlabeled-fallback verdict, and actual release-gate
  subprocess exit with a synthetic disabled PluginManager. PTY test child
  clears inherited `HERMES_HOME` so it cannot target another profile.
- Unit suite after correction: 94 tests pass locally, including with an
  outer `HERMES_HOME` set. Checksums regenerated and verified.

Host integration remains open (native loader, real session reader,
gateway labels, Desktop/auth, legacy dashboard on an accessible 1.0.7
runtime). HP account isolation was not weakened.

## Fresh-CLI native reader fix — December 19, 2026

Codex's HP host test on a verified 1.0.7 source archive found valid
sourced proposals refused at preview in a fresh
`python -m hermes_cli.main decision-ledger` process:
`dispatch_tool` answered `{"error": "Unknown tool: session_search"}`
because nothing had imported `tools.session_search_tool` yet. It failed
closed; preloading the module made the same proposal work, and the
integration scripts masked the failure by importing it explicitly.

Fix: the plugin now ensures the native reader itself — at registration
(when dispatch is available) and again in the CLI console handler —
via a feature-detected, failure-isolated import of
`tools.session_search_tool`. Hosts without it keep fail-closed behavior.
Integration scripts no longer preload the reader. Regression tests:
registration ensures the reader, and a cross-process sourced confirm
succeeds with no reader preload. 96 unit tests pass locally; checksums
regenerated and verified. Prepared on PR #1 only; not merged, re-pinned,
or deployed. Codex rerun on the corrected head is the independent check.
