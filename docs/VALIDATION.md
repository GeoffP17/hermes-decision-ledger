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
