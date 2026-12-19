# v0.3.2 validation — November 10, 2026

- 67 isolated unit/regression tests pass, including console PTY checks and read-only reader lifecycle/pagination/tamper checks.
- Official prepared-runtime `hermes plugins validate PATH --install-deps --json`: all 15 checks pass, zero warnings, host_ready=true. Validator source: 396fe52bccfb1b60907ed8716cfd12f4d0d95bee.
- Independent API import and temporary-database checks pass: missing storage not created, POST refused, invalid pagination rejected, existing scope matches, database bytes unchanged.
- Official `hermes dashboard` was built and launched on loopback in an isolated test profile with the installed plugin. The real Decision Ledger tab loaded successfully. No host code was patched.
- Created one explicitly labeled TEST RECORD ONLY proposal through the real model-tool Service API, without making a model call. The board read its exact scope/token/status. It stayed proposed and was absent from the Confirmed filter.
- Search, no-match filtering, Refresh and proposal-review guidance inspected in the real dashboard. A 390px view rendered legibly without horizontal overflow. Browser viewport restored afterward.
- An unauthenticated HTTP receipt request returned 401. Dashboard viewing/search/filtering left SQLite database SHA256 unchanged.

These are local author-run checks, not independent maintainer validation. No user approval was created. No live HP install, profile SQLite/config, paid provider or model setting was changed. Native Hermes Desktop uses a different frontend SDK and is not claimed compatible. Full human approval/fresh-chat conflict demonstration has not been re-recorded for v0.3.2.

# v0.4.0 validation — December 19, 2026 (local build; host checks pending)

Local (author-run, Python 3.12.3; Hermes 1.x hosts run Python 3.14 — code is
written compatible with both, 3.14 behavior itself is host verification):

- Unit suite: 92 tests pass (`python3 -m unittest discover -s tests
  -p 'test*.py'`), including hash-chain tamper detection (partial edit,
  insertion, deletion, reordering, pre-chain migration/anchoring), slash
  routing/redaction matrix, registration with/without optional host APIs and
  broken storage, CLI/standalone console flows, real-PTY two-step
  confirmation, and GET-only board API shape.
- Baseline before changes: 67 tests pass on v0.3.2 (6e63bcf).

NOT yet verified — requires a real Hermes 1.0.7 host (Phase 0):

- Plugin loads; draft/list/show work; existing receipts read back.
- Approval attempts via typed CLI `/decisions approve`, a messaging surface,
  and asking the model to approve all refuse (live routing labels).
- `hermes decision-ledger` opens the console in a foreground terminal and is
  unreachable from the gateway/model; sourced proposal confirms there.
- Desktop Decision Board pane renders; receipts endpoint authenticated
  (unauthenticated non-loopback still 401); legacy dashboard behavior.
- `hermes plugins validate` / `doctor` output on 1.0.7.
- Windows and macOS console runs (implemented, no host available locally).
- Integration scripts (`native_smoke.py`, `process_restart.py`,
  `native_checks.py`, `release_gate.py`) against a 1.x checkout; SessionDB
  seeding may need host adaptation.

Historical sections above describe 0.3.x validation and are unchanged.
