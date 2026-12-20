# Checkpoint — Decision Ledger 0.4.0 build

- **Who:** Muse (subagent build, coordinator), 2026-12-19. Repo owner
  GeoffP17 approved the full 0.4.0 repositioning and explicitly approved
  executing/testing the cloned repo code and running git inside it
  (2026-12-19 ~01:03 PST) after a system execution-risk check flagged the
  clone.
- **Where:** branch `v0.4.0-repositioning`, based on `6e63bcf` (v0.3.2).
  Originally built locally in `~/workspace/decision-ledger/repo` as five
  commits; published 2026-12-19 as a single snapshot commit (`da9835e`)
  via the GitHub API after Muse's app write access was fixed, and opened
  as PR #1. The five-commit history is preserved in the patch handed off
  via Drive (`decision-ledger-0.4.0.patch`), which ChatGPT independently
  applied and test-verified (92 tests) before publishing. Catalog not yet
  re-pinned; that follows the merge.
- **What was built:** Phase 1 compatibility/correctness (slash kwargs tolerance, optional-API guards, lazy DB, single DB-path derivation, UTF-8 console, no REFUSED after committed confirm, permission tightening, explicit read transactions, line-ending-normalized installed-file hashes + regen script, manifest v2, requires_hermes >=0.19); Phase 2 portability (`hermes decision-ledger` foreground console via register_cli_command, sourced proposals confirmable there, standalone fallback with Windows import fix and documented per-platform checks, Desktop read-only board pane + legacy board kept, redacted slash reads + refusal logging, linux/macos/windows claim with Windows/macOS host-unverified); hash-chained operator events with pre-chain migration/anchoring; approval-ledger repositioning (README, plugin.yaml, CHANGELOG-0.4.0.md, catalog draft in docs/catalog-draft-0.4.0.yaml, not submitted). Boundary unchanged: model cannot approve, slash mutations refused, board GET-only, typed review code + digest revalidation preserved.
- **Verified how:** `python3 -m unittest discover -s tests -p 'test*.py'` → 92 tests, OK (local Python 3.12.3), including 25 new tests: hash-chain tamper detection/migration, routing/redaction matrix, registration/console/manifest/board shape. `node --check` on desktop/plugin.js and dashboard/board.js. API shapes verified against NousResearch/hermes-agent main @ c66caaa2 / v1.0.7 by a research subagent (register_cli_command >=0.8, Desktop SDK >=0.19, manifest v2 fields, catalog schema).
- **Evidence:** unit suite output summarized above; `docs/VALIDATION.md`
  v0.4.0 section; `CHANGELOG-0.4.0.md`. Baseline v0.3.2 suite: 67 tests OK
  before changes.
- **Not verified at build time (host-only):** superseded by the host
  verification section below (2026-12-19). Remaining unverified items are
  listed there.
- **Next action owner:** user — review and merge PR #1, then catalog
  re-pin with the merged commit SHA. Decisions flagged for user:
  requires_hermes floor, legacy dashboard keep/remove (kept in this
  build), platforms claim.

## Host verification — 2026-12-19 (Muse via SSH to user's HP)

- **Who/where:** Muse, over Tailscale SSH as `hermes` on the user's HP
  Pavilion (Ubuntu), user-approved isolated test home
  `/home/hermes/decision-ledger-test-home` (left in place for inspection;
  source copy at `/home/hermes/decision-ledger-test-src`). Live Hermes home,
  config and running gateway untouched. Host: Hermes Agent v1.0.7,
  Python 3.14.9. Decision Ledger was not installed live; this was a fresh
  test install of this branch (copied into `$HERMES_HOME/plugins/decision-ledger`,
  the supported local mechanism; `plugins install` takes catalog/Git only).
- **Verified:**
  - `plugins list` shows decision-ledger enabled 0.4.0 after
    `plugins enable --no-allow-tool-override`.
  - `plugins validate`: all checks pass (manifest, requires_hermes,
    loadable `__init__.py` + `desktop/plugin.js`, capability probe
    register() in isolation, declared tools/hooks match, security scan
    safe, desktop surface inside SDK). `plugins doctor --ci`: OK,
    1 tool, 0 hooks, exit 0.
  - Unit suite on host Python 3.14.9: 92 tests, OK.
  - Real PluginManager load (`discover_plugins()` in test home):
    decision-ledger enabled, no error; `_cli_commands == ['decision-ledger']`;
    `/decisions` slash registered. Draft via real tool registry dispatch.
  - Slash label matrix via real `invoke_plugin_command`: trusted
    (platform=cli, source=None, session) gets preview + full reads;
    local+source, telegram+source, cli+source, cli-without-session,
    tui, desktop all refuse approve and redact list/show (no scope leak).
    Source label semantics confirmed in host source: classic CLI passes
    platform="cli"/source=None (cli.py `_run_plugin_slash_command`);
    messaging gateway passes a SessionSource object and
    platform=source.platform.value (gateway/run_inbound_hooks.py);
    tui_gateway RPC passes source=None, platform=session source or
    "desktop"/"tui" (tui_gateway/methods_tools_plugin_commands.py) — a
    session whose stored source is literally "cli" would present trusted
    labels to slash mutations via command.dispatch; known label-trust
    limit, console remains the boundary.
  - `hermes decision-ledger --help` OK (no action arguments); non-TTY
    invocation refuses, exit 2. Under a pty: console opened, approve →
    exact preview → typed confirm code → receipt CONDITIONAL (conditions
    present), "Event chain: verified, head 0b9ec479371b5af2 (1 chained)".
    Standalone operator_console.py refuses non-interactive pipes.
  - Board backend exercised in-process: single route `GET /receipts`,
    chain state ok with head, receipt listed. DB at
    test-home/plugin-data/decision-ledger/ledger.sqlite3 (0600, dir 0700).
  - Boundary architecture: `_cli_commands` is consumed only by
    hermes_cli/main.py `_register_plugin_cli_commands` → argparse
    subparsers (handler_fn as func default). No reference in gateway/,
    agent/ or tools/ — gateway/model dispatch cannot invoke CLI
    subcommands; only executing the `hermes` binary in a terminal can,
    and the handler additionally requires stdin+stdout TTY.
  - Desktop: discovery shape confirmed in host source
    (desktop/plugin.js loadable entry; desktop_plugin_halves.py copies
    the desktop/ half to the desktop-plugins root for Electron/Webapp);
    validate's desktop-surface lint passed.
  - Sourced draft with nonexistent session refuses cleanly
    ("source could not be read from native history"); positive sourced
    path not exercised — test home has no sessions and creating one
    needs a model turn.
- **Still unverified:** live gateway routing labels end-to-end (messaging
  surface, typed CLI through gateway delegation), Desktop pane
  rendering, positive sourced-proposal confirm, Windows/macOS console.
- **Next action owner:** user — review and merge PR #1 (published
  2026-12-19 as snapshot commit `da9835e`; documentation discrepancies
  found by ChatGPT's independent audit reconciled in a follow-up commit
  on the branch), then catalog re-pin after merge.

## Security correction checkpoint — 2026-12-19 (Codex finding)

- **Who:** Muse, at the owner's direction, treating Codex's handler-level
  approval bypass as a release blocker. Codex finding recorded at the top
  of the Drive Master Brief.
- **What changed:** slash handler refuses every mutation and redacts every
  read unconditionally (no trust in caller-supplied routing labels);
  native choice-panel review removed; approval/attestation fail closed on
  changed/missing/unavailable source evidence (reject/revoke still
  available); `release_gate.py` disabled branch reports inconclusive
  instead of a false-positive pass; integration scripts updated to assert
  trusted-label refusal and foreground-only confirmation.
- **Verified:** regression tests reproduce Codex's bypass labels with no
  state change; 88 unit tests pass locally; checksums regenerated and
  verified. Prepared on PR #1 branch only.
- **Not done:** no merge, no catalog re-pin, no deployment, no weakening
  of HP account isolation, no live-install changes.
- **Next owner:** Codex independent rerun in a fresh isolated HP home
  (prioritizing stored-cli gateway routing), then owner merge decision.

## Codex retest correction checkpoint — 2026-12-19

- **Who:** Muse, at the owner's direction, from Codex's independent
  retest recorded at the top of the Drive Master Brief.
- **What changed:** source-session identity verified (resolved session id
  must match stored evidence); sourced reject/revoke allowed without a
  source reader (standalone included), approve/satisfy still require one;
  release-gate unlabeled fallback removed (inconclusive, exit 2);
  regression tests for session mismatch, sourced satisfy drift, no-reader
  withdrawals, and actual gate exit; PTY child clears inherited
  HERMES_HOME.
- **Verified:** 94 unit tests pass locally (including with outer
  HERMES_HOME set); checksums regenerated and verified; prepared on PR #1
  branch only.
- **Not done:** no merge, no catalog re-pin, no deployment, no HP account
  isolation change, no live-install changes.
- **Next owner:** Codex/host integration on an accessible isolated 1.0.7
  runtime, then owner merge decision.

## Fresh-CLI reader checkpoint — 2026-12-19

- **Who:** Muse, at the owner's direction ("fix the blocker"), from
  Codex's HP host test in the Drive Master Brief.
- **Blocker:** fresh CLI sourced approval refused because
  `tools.session_search_tool` was not loaded, so dispatch answered
  "Unknown tool: session_search" (fail-closed, no unauthorized approval).
- **Fix:** plugin ensures the native reader at registration and in the
  CLI handler (feature-detected import); integration scripts no longer
  preload it; cross-process sourced-confirm regression test without
  preload added. 96 unit tests pass; checksums verified.
- **Not done:** no merge, re-pin, deployment, or live-install change.
- **Next owner:** Codex rerun on corrected head; owner merge decision.
