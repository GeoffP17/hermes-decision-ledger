# Hermes Decision Ledger: Human Approval for AI Decisions

**What exactly did I agree to? Nothing extra.**

![Decision Board running inside the official Hermes web dashboard](docs/decision-board-preview.jpg)

*Isolated Hermes dashboard with a test proposal. No user approval was created.
(0.3.2 screenshot; the 0.4.0 board adds the same read-only view to Hermes
Desktop and shows hash-chain status.)*

Decision Ledger is an **approval ledger** for Hermes: it keeps **approval
receipts** — the exact scope, exclusions and conditions you personally
confirmed — across sessions, so "I approved research" can never quietly become
"I approved deployment." The model can draft a proposal and read receipts back.
**The model cannot approve.** Only you, in a foreground terminal, can turn a
proposal into a receipt, and only after inspecting the exact uncommitted
preview and typing a one-time review code.

This is recordkeeping, not an execution gate: it does not stop the model from
acting through other tools, and a missing receipt means *unknown*, not denied.
What it gives you is a durable, checkable answer to "what exactly did I agree
to?" — with replacements, revocations and condition attestations preserved as
history instead of overwritten.

## What's new in 0.4.0

- **Confirmation console as a Hermes CLI command.** Run `hermes decision-ledger`
  in a foreground terminal on the Hermes host. Same two-step preview → typed
  review code → digest revalidation as before; no action arguments, so there is
  nothing for a script or agent to invoke with an approval attached. Proposals
  with attached conversation evidence can now be confirmed here, because the
  in-process console can re-verify the source before you confirm.
- **Standalone fallback kept.** `operator_console.py` still works for one more
  release (and now imports on Windows). It still refuses evidence-attached
  proposals — use `hermes decision-ledger` for those.
- **Decision Board in Hermes Desktop.** A read-only Desktop pane (plus the
  legacy dashboard board) shows receipts, exact scope, conditions and the
  decision trail. The board has no approve button and no mutation endpoint; for
  a pending proposal it only displays the console command.
- **Event hash chain.** Every operator event (approve/reject/revoke/satisfy/
  supersede) is hash-chained to the previous one. Reads verify the chain and
  surface a clear failure state if history was edited, inserted into, deleted
  from or reordered outside the plugin. Pre-0.4.0 history is marked pre-chain
  and anchored, never rewritten. See "Honest limits" for what this does and
  does not prove.
- **Slash reads redacted off the local CLI.** `/decisions list` and `show` on
  messaging/Desktop/gateway surfaces now return status/project/topic/token
  only — scope, conditions and evidence stay on the local CLI and the board.
  Slash mutations remain refused everywhere; routing labels are not human
  proof, so they never authorize a state change.
- **Cross-platform console checks.** POSIX keeps UID/DB-owner/foreground-TTY
  checks. Windows gets TTY + database reparse-point checks with an explicitly
  documented same-user profile assumption (see Known issues — Windows is not
  yet host-verified).

## Working flow

1. Ask Hermes explicitly: "Use Decision Ledger to draft a proposal for
   personal-website / hosting: Research free hosting options only. Creating
   accounts, spending money, deploying, and publishing are excluded." The
   proposal has an exact `ID:DIGEST` token and is **not approval**.
2. In a **foreground terminal** on the Hermes host, run:

   ```sh
   hermes decision-ledger
   ```

   (Fallback: `python3 -u /path/to/plugins/decision-ledger/operator_console.py`
   as the user that owns the Hermes profile data. For a container install, open
   an interactive terminal inside that container as its data-owning user first.)
3. At the `operator>` prompt, enter `list personal-website hosting` (read-only),
   then `approve ID:DIGEST`. The exact scope and conditions appear in an
   **UNCOMMITTED PREVIEW**. Nothing has been approved yet.
4. Only after personally inspecting that preview, enter the displayed
   `confirm CODE` in that same session within 15 minutes — or `cancel CODE` /
   `quit` to leave it unapproved. Confirmation revalidates the live proposal,
   state revision, nonce, preview and (for sourced proposals) the source
   evidence before committing.
5. In any later session, ask Hermes to show the receipt. A new proposal to
   deploy or publish is still unapproved until you confirm it the same way.

Never ask an agent to launch the console or type the confirmation for you.
Gateway, Desktop, messaging and model-tool approvals are refused by design:
Hermes routes those surfaces through its gateway, and routing labels cannot
establish that a human, rather than the model, sent the command.

### Interactive paste handling

The console accepts **one line per `operator>` prompt**. Pasting a whole chat
answer or several command lines can queue unrelated inputs, including `quit`,
and leftover text may run in your shell after the console exits. Copy exactly
**one command line** and wait for the next prompt. A pending confirmation only
accepts the review code generated in this same running session; exiting cancels
it. This reduces confusion but does not claim to block every multi-line paste.

## Operator console commands

```text
list [PROJECT [TOPIC]]
show ID
approve ID:DIGEST [replace OLD_ID:OLD_DIGEST]
reject ID:DIGEST
revoke ID:DIGEST
satisfy ID:DIGEST EVIDENCE_NOTE_FOR_ALL_CONDITIONS
confirm REVIEW_CODE
cancel REVIEW_CODE
help
quit
```

Finalizing a receipt requires two separate terminal inputs in the same
process. Cancellation, expiration, a wrong code, a changed proposal or an
intervening state transition refuses confirmation. `satisfy` records your
**attestation** about all conditions, not an independently verified test.
Replacing an active receipt retires the prior scope even if the new one has
unfulfilled conditions. A missing receipt means **unknown**, not universal
denial, and does not revoke permissions given through any other channel.

## Installation

Requires Hermes >= 0.19 (Desktop Plugin SDK); developed against 1.0.7. Newer APIs are feature-detected — on older hosts the standalone `operator_console.py` and legacy dashboard board remain the surfaces. Install through the normal Hermes plugin workflow,
enable the plugin, and restart Hermes:

```sh
hermes plugins enable decision-ledger
hermes plugins doctor decision-ledger
```

No core fork, credentials, external network requests, additional Python
packages, telemetry, or background services. Receipts live in profile-local
SQLite at `<HERMES_HOME>/plugin-data/decision-ledger/ledger.sqlite3`, created
lazily on first use with owner-only permissions where the platform supports
them. Back up the database before upgrading; do not overwrite newer receipts
with an older backup.

## Honest limits

- **Recordkeeping, not a gate.** The plugin does not execute approved work,
  check conditions itself, or stop the model acting via unrelated tools.
  Capture and recall depend on the assistant using the tool; ask for Decision
  Ledger explicitly.
- **Not human identity proof.** TTY/owner checks and the typed review code
  reduce accidental and remote-UI confusion. They are not cryptographic
  authentication.
- **Same-user bypass remains possible.** A process or agent that can run
  arbitrary Python or write the SQLite file as the same OS user can bypass
  application checks or forge receipts. The 0.4.0 hash chain makes *partial*
  edits — changing, inserting, deleting or reordering individual events —
  detectable on read. It does not stop a same-user attacker who rewrites and
  recomputes the whole chain, and it is not a signature. Store the profile
  path securely; do not expose the host terminal or database to untrusted
  agents.
- **Evidence is interpretation.** Attached conversation excerpts are
  re-verified against session history at draft and confirmation time when the
  host API allows, but the proposal text remains the model's interpretation
  until you confirm the exact scope.
- **Conditions are attestations.** `satisfy` records that you said the
  conditions were met; nothing independently verifies them.

## Security, privacy, and retention

The plugin stores proposed/confirmed text, selected conversation evidence,
source/message IDs, exact command text and timestamps in the profile-local
database above. Some receipt content can be sensitive. Source verification may
read native session history outside the plugin data directory via Hermes APIs.
No off-machine upload. Retention is indefinite until you manage the profile's
ledger data yourself. The board needs the host's authentication and displays
private scope text to that authenticated session; it does not serve a public
website. Slash-command reads are always redacted (status only), and the slash handler
refuses every mutation whatever routing labels the caller supplies;
foreground-console exclusivity is enforced in the handler, not by trusting
labels such as platform="cli".

## Known issues

- **Windows is implemented but not host-verified.** The console imports and
  runs its Windows check path (TTY, database exists and is not a reparse
  point, documented same-user profile ACL assumption instead of POSIX
  UID/foreground-process-group checks), but no Windows host was available to
  test 0.4.0. Treat Windows support as provisional until verified.
- **macOS** uses the POSIX check path and is expected to work, but was not
  host-verified for 0.4.0 either.
- **Host verification (2026-12-19, Hermes 1.0.7 / Python 3.14.9, isolated
  test home):** plugin enabled at 0.4.0; `hermes plugins validate` all
  checks pass; doctor OK; 92 unit tests pass on 3.14.9; CLI console
  end-to-end confirm with verified hash chain; boundary
  confirmed in Hermes source (`register_cli_command` consumed only by the
  CLI argument parser, no gateway/agent/tools references); Board API
  GET-only with chain ok. Still unverified: live gateway routing
  end-to-end (real messaging surface), Desktop pane rendering, positive
  sourced-proposal confirm, Windows/macOS console runs. See
  `docs/VALIDATION.md` and `CHECKPOINT-0.4.0.md`.
- **Security correction (2026-12-19, Codex finding):** the slash handler
  previously trusted caller-supplied labels (platform="cli", source=None,
  session id), and Codex reproduced a committed approval by injecting them.
  The handler now refuses every slash mutation and redacts every slash read
  unconditionally; the native choice-panel review path is removed. Approval
  or condition attestation is also refused while attached source evidence is
  changed, missing, or unavailable — including a different resolved
  session identity with identical messages (reject/revoke remain
  available, including without a source reader).
  Regression tests reproduce the bypass labels. See `docs/VALIDATION.md`.
- The legacy web-dashboard board is kept for hosts that still serve it; the
  standalone dashboard is deprecated upstream, so Desktop is the primary
  board surface going forward.

## Tests

```sh
python3 -m unittest discover -s tests -p 'test*.py'
```

96 isolated tests: ledger state machine, hash-chain tamper
detection (partial edit, insertion, deletion, reordering, pre-chain
migration), slash routing/redaction matrix including injected trusted labels, registration with and without
optional host APIs, CLI/standalone console flows including a real-PTY
two-step confirmation, and board API shape (GET-only). Host-only integration
scripts in `tests/` (`native_smoke.py`, `process_restart.py`,
`native_checks.py`, `release_gate.py`) run against a real Hermes checkout and
are not part of the unit suite.

MIT licensed. No changes to Hermes internals.
