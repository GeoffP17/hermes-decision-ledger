"""Hermes adapter using public tool, command and storage APIs only."""
from __future__ import annotations

import json
import logging
import shlex
import sqlite3
import sys
import unicodedata

from .core import Ledger, LedgerError, canonical, digest, text

log = logging.getLogger("decision_ledger")


PROMPT = """Decision Ledger distinguishes proposed work from explicit operator receipts.
Use decision_ledger to preserve a decision the user wants recorded, or recall registered decisions.
Do not require bookkeeping confirmation for routine work already authorized by the user.
A missing receipt or proposed entry does not invalidate approval evidenced elsewhere;
read the original user instructions rather than treating this ledger as a permission gate.
Draft the exact scope and every condition, reuse the same project/topic for alternatives.
The local operator MUST see the ledger's own preview before confirming an approval.
Direct the user to `hermes decision-ledger` in a separate foreground terminal
(fallback: bundled operator_console.py, same protocol).
At operator> they type approve ID:DIGEST, inspect PREVIEW, then personally type confirm REVIEW_CODE.
Do not recommend /decisions approve or /decisions confirm: the slash handler
itself refuses every mutation, whatever routing labels the caller supplies.
Never launch the operator or enter its commands on the user's behalf.
Historical conversation evidence remains an unconfirmed interpretation. A quotation,
an assistant summary, a bare yes or a later proposal does not become a receipt.
Only the local user command can approve, reject, revoke, replace or attest conditions.
Never execute a /decisions command through terminal, subprocess, another tool or agent.
Report scope, conditions and missing coverage. A ledger receipt is evidence, not tool
permission: continue following the user's instructions and the host's actual safeguards.
"""


SCHEMA = {
    "name": "decision_ledger",
    "description": "Approval ledger: draft or recall exact approval receipts — what exactly was agreed, with conditions and exclusions. Model tools cannot approve. Historical source text is context, not authorization. Human approval uses the foreground `hermes decision-ledger` console (fallback operator_console.py): approve ID:DIGEST then confirm REVIEW_CODE after preview. Slash-command mutations are refused unconditionally; never run the operator for the user.",
    "parameters": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "action": {"type": "string", "enum": ["draft", "list", "show"]},
            "project": {"type": "string", "description": "Stable lowercase project key; list all topics when checking authority."},
            "topic": {"type": "string", "description": "Reuse for alternatives to the SAME decision. Different keys do not resolve semantic overlap."},
            "scope": {"type": "string", "description": "Exact proposed scope, not an assertion that it was already approved."},
            "conditions": {"type": "array", "items": {"type": "string"}},
            "source_session": {"type": "string", "description": "Optional native session id, same profile only."},
            "source_message": {"type": "integer", "description": "Native message anchor; fetched with surrounding user/assistant messages."},
            "id": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"},
        },
        "required": ["action"],
    },
}


class Service:
    def __init__(self, ledger, dispatch=None):
        # `ledger` may be a Ledger or a zero-arg factory returning one.
        # The factory form defers all storage access until first use, so
        # plugin load cannot fail on read-only or unmounted profile storage.
        self._ledger = ledger if isinstance(ledger, Ledger) else None
        self._ledger_factory = None if isinstance(ledger, Ledger) else ledger
        self.dispatch = dispatch

    @property
    def ledger(self):
        if self._ledger is None:
            self._ledger = self._ledger_factory()
        return self._ledger

    def source(self, session_id, message_id):
        session_id = text(session_id, "source_session", 200)
        if "/" in session_id or session_id.startswith("@"):
            raise LedgerError("source must be a plain session id in this profile")
        if type(message_id) is not int or message_id < 1:
            raise LedgerError("source_message must be a positive integer")
        if not self.dispatch:
            raise LedgerError("native session reader is unavailable")
        raw = self.dispatch("session_search", {"session_id": session_id,
                    "around_message_id": message_id, "window": 5})
        result = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(result, dict) or result.get("error") or result.get("success") is False:
            raise LedgerError("source could not be read from native history")
        if result.get("mode") != "scroll" or not isinstance(result.get("messages"), list):
            raise LedgerError("unexpected native session result; refusing to invent evidence")
        messages = []
        for m in result["messages"]:
            if (not isinstance(m, dict) or type(m.get("id")) is not int
                    or not isinstance(m.get("role"), str) or not isinstance(m.get("content"), str)
                    or m.get("content_truncated")):
                raise LedgerError("source window contains unsupported or incomplete messages")
            messages.append({k: m.get(k) for k in ("id", "role", "content", "timestamp")})
        if len(messages) > 11 or len({m["id"] for m in messages}) != len(messages):
            raise LedgerError("invalid source window")
        if not any(m["id"] == message_id for m in messages):
            raise LedgerError("source anchor is absent")
        if len(canonical(messages).encode("utf-8")) > 64000:
            raise LedgerError("source window exceeds 64 KB; choose a smaller source exchange")
        resolved = text(result.get("session_id"), "resolved source session", 200)
        return {"session_id": resolved, "message_id": message_id,
                "link": f"@session:{resolved}", "messages": messages, "digest": digest(messages),
                "meaning": "native message snapshot; interpretation unconfirmed; later/cross-session changes may be missing"}

    def view(self, item, chain=None):
        item = dict(item)
        if chain is not None:
            item["chain"] = chain
        elif "chain" not in item:
            try:
                item["chain"] = self.ledger.chain_status()
            except Exception:
                item["chain"] = None
        item["review_available"] = False
        evidence = item.get("evidence")
        if evidence:
            try:
                live = self.source(evidence["session_id"], evidence["message_id"])
                by_id = {m["id"]: m for m in live["messages"]}
                # Session identity is part of the evidence: identical
                # message fields under a different resolved session id
                # (e.g. a lineage rebind) are not the stored original.
                intact = (live.get("session_id") == evidence["session_id"]
                          and all(by_id.get(m["id"]) == m
                                  for m in evidence["messages"]))
                item["source_check"] = "unchanged" if intact else "changed_or_missing"
            except (ValueError, TypeError, KeyError, OSError, RuntimeError):
                item["source_check"] = "unavailable"
            if item["source_check"] != "unchanged":
                item["warning"] = "Original conversation evidence cannot currently be verified. Approval and condition attestation are refused until the original evidence is restored or a new draft is created; reject/revoke remain available."
        else:
            item["source_check"] = "no historical source attached"
        item["card"] = card(item)
        return item

    def tool(self, args, **_context):
        try:
            if not isinstance(args, dict) or set(args) - set(SCHEMA["parameters"]["properties"]):
                raise LedgerError("unknown arguments; tools cannot change approval status")
            action = args.get("action")
            if action == "draft":
                source_session, source_message = args.get("source_session"), args.get("source_message")
                if (source_session is None) != (source_message is None):
                    raise LedgerError("source_session and source_message must be supplied together")
                evidence = self.source(source_session, source_message) if source_session is not None else None
                # Validate size of the ACTUAL displayed card before persisting a
                # model-authored draft. Overlong cards must never force a blind path.
                from .core import key
                proposal = {"project": key(args.get("project"), "project"),
                            "topic": key(args.get("topic"), "topic"),
                            "scope": text(args.get("scope"), "scope"),
                            "conditions": args.get("conditions") or [],
                            "evidence": evidence, "status": "proposed",
                            "token": "0" * 12 + ":" + "0" * 16,
                            "review_available": False, "source_check": "not checked"}
                if not isinstance(proposal["conditions"], list):
                    raise LedgerError("conditions must be a list")
                if len(card(proposal)) > 9500:
                    raise LedgerError("draft is too long to review safely; shorten scope, conditions or source context")
                result = self.ledger.draft(args.get("project"), args.get("topic"), args.get("scope"),
                                           args.get("conditions"), evidence)
                return canonical({"ok": True, "decision": self.view(result)})
            if action == "show":
                return canonical({"ok": True, "decision": self.view(self.ledger.get(args.get("id")))})
            if action == "list":
                result = self.ledger.list(args.get("project"), args.get("topic"),
                                           args.get("offset", 0), args.get("limit", 50))
                result["decisions"] = [self.view(r, chain=result.get("chain")) for r in result["decisions"]]
                return canonical({"ok": True, **result})
            raise LedgerError("tools support draft/list/show only; approval is a local user command")
        except (ValueError, TypeError, KeyError, sqlite3.Error, OSError, RuntimeError) as exc:
            return canonical({"ok": False, "error": str(exc)})

    def _preview_content(self, item, action, replace=None, note=None):
        """The complete authoritative display; its digest is bound to confirmation."""
        shown = self.view(item)
        # Fail closed on positive reliance: an approval (including a
        # conditional approval or replacement) or a condition attestation
        # must not be recorded while the attached source evidence is
        # changed, missing, or unavailable. The retained snapshot alone is
        # not enough, because the operator can no longer verify it against
        # the original exchange. Reject/revoke remain available: withdrawing
        # or refusing a decision must not be trapped by missing evidence.
        if action in {"approve", "satisfy"} and item.get("evidence"):
            if shown.get("source_check") != "unchanged":
                raise LedgerError(
                    "refusing confirmation: attached source evidence is "
                    + str(shown.get("source_check"))
                    + "; restore the original evidence or create a new draft "
                      "before approving. No decision changed.")
        out = ["UNCOMMITTED OPERATOR PREVIEW — NO DECISION CHANGED",
               "Requested action: " + action.upper(), shown["card"]]
        if note:
            out += ["Operator attestation note (not independently verified):"] + display_lines(note)
        if action == "satisfy":
            out.append("WARNING: This attests ALL listed conditions by operator statement; no evidence is auto-verified.")
        if replace:
            old = self.ledger.get(replace.split(":")[0])
            if old["token"] != replace:
                raise LedgerError("stale or incorrect replacement token")
            out += ["WARNING: Confirming replacement immediately retires the following receipt, even if NEW is conditional:",
                    self.view(old)["card"]]
        out.append("PREVIEW ONLY. In the separate operator console (`hermes decision-ledger` or operator_console.py), personally enter confirm REVIEW_CODE after inspecting every line. Slash-command mutations are refused unconditionally.")
        result = "\n\n".join(out)
        if len(result) > 10000:
            raise LedgerError("decision is too long to review safely; create a smaller draft; no decision changed")
        return result

    def _prepare(self, token, action, session_id, raw_args, replace=None, note=None):
        item = self.ledger.get(token.split(":")[0])
        if token != item["token"]:
            raise LedgerError("stale or incorrect decision token")
        shown = self._preview_content(item, action, replace, note)
        challenge = self.ledger.prepare_review(token, action, session_id=session_id,
                         command="operator> " + raw_args, preview=shown,
                         replace=replace, note=note)
        return challenge, shown

    def _confirm(self, code, session_id):
        review = self.ledger.get_pending_review(code, session_id)
        item = self.ledger.get(review["proposal_id"])
        shown = self._preview_content(item, review["action"],
                                      review["replace_token"], review["note"])
        updated = self.ledger.confirm_review(code, session_id, shown)
        # The receipt is committed at this point. Rendering must never turn
        # a recorded decision into a reported refusal.
        try:
            return card(self.view(updated))
        except Exception:
            return ("Decision recorded: " + updated["project"] + " / " + updated["topic"]
                    + " is now " + updated["status"] + " (receipt " + updated["token"] + ").")

    def command(self, raw_args, *, source=None, session_id="", session_key="",
                platform="", **_context):
        """Slash surface: read-only and redacted, unconditionally.

        Foreground-console exclusivity is enforced here, in the handler,
        not by trusting caller-supplied routing labels. Labels such as
        platform="cli", source=None and a session id are claims any
        programmatic caller can present (Codex reproduced a committed
        approval by injecting exactly those labels), so they authorize
        nothing: every mutation verb is refused, and list/show never
        serve full scope or evidence text on this surface. The only
        confirmation path is the foreground operator console
        (`hermes decision-ledger`, fallback operator_console.py), which
        is not registered as a slash command, model tool, or gateway
        surface.
        """
        try:
            words = shlex.split(raw_args)
            if not words:
                return HELP
            action = words.pop(0)
            if action == "list":
                if len(words) > 2:
                    raise LedgerError("usage: /decisions list [PROJECT [TOPIC]]")
                r = self.ledger.list(*(words + [None] * (2 - len(words))))
                lines = ["Decision Ledger — registered decisions (redacted on this surface; "
                         "full scope is available in `hermes decision-ledger` or the "
                         "Decision Board)"]
                for i in r["decisions"]:
                    lines.append(f"[{i['status'].upper()}] {i['project']} / {i['topic']}  receipt {i['token']}")
                if r["next_offset"] is not None:
                    lines.append("More records exist; use decision_ledger list offset=" + str(r["next_offset"]))
                return "\n".join(lines)
            if action == "show" and len(words) == 1:
                item = self.ledger.get(words[0].split(":")[0])
                return (f"[{item['status'].upper()}] {item['project']} / {item['topic']}\n"
                        f"Receipt: {item['token']}\n"
                        "Full scope and evidence are redacted on this surface. "
                        "Use `hermes decision-ledger` or the Decision Board to read "
                        "the exact receipt.")
            if action in {"review", "approve", "reject", "revoke", "satisfy",
                          "confirm", "cancel"}:
                # Audit trail for refused mutations: labels only, never
                # scope text or tokens. Refusal does not depend on labels.
                log.warning("refused /decisions %s: slash mutations are "
                            "unconditionally refused "
                            "platform=%r source_present=%s session_present=%s",
                            action, platform, source is not None, bool(session_id))
                raise LedgerError(
                    "Decision changes require the local foreground operator "
                    "console. The slash handler refuses every mutation, "
                    "whatever routing labels the caller supplies. Run "
                    "`hermes decision-ledger` in a separate foreground "
                    "terminal (fallback: bundled operator_console.py): "
                    "approve ID:DIGEST, inspect PREVIEW, then personally "
                    "type confirm REVIEW_CODE.")
            raise LedgerError(HELP)
        except (ValueError, TypeError, KeyError, sqlite3.Error, OSError, RuntimeError) as exc:
            return "Decision Ledger: " + str(exc)


HELP = """Approval ledger: what exactly did you agree to?
Human changes happen only in a separate foreground terminal: run
`hermes decision-ledger` (fallback: bundled operator_console.py).
At operator>: approve ID:DIGEST, inspect PREVIEW, then personally type confirm REVIEW_CODE.
Never paste transcripts; enter ONE command line at a time.
This slash surface is read-only and redacted to status/project/topic/receipt,
whatever routing labels the caller supplies; full scope needs the operator
console or the Decision Board. Slash mutation verbs are refused unconditionally.
/decisions list [PROJECT [TOPIC]]
/decisions show ID
Only an explicit second confirmation in the foreground console changes status;
previews expire in 15 minutes. Replacing retires OLD immediately, even if NEW
has unmet conditions. Historical evidence remains unconfirmed; missing records
mean unknown."""

def display_lines(value):
    """Indent ALL untrusted lines and visibly escape Unicode control/format chars."""
    if not isinstance(value, str):
        value = str(value)
    clean = []
    for ch in value:
        if ch == "\t":
            clean.append("    ")
        elif ch == "\n":
            clean.append("\n")
        elif unicodedata.category(ch) in {"Cc", "Cf"}:
            clean.append("\\u%04X" % ord(ch) if ord(ch) <= 65535 else "\\U%08X" % ord(ch))
        else:
            clean.append(ch)
    return ["    | " + line for line in "".join(clean).split("\n")]


def card(item):
    lines = [f"[{item['status'].upper()}] {item['project']} / {item['topic']}",
             "Scope (untrusted proposed content):"] + display_lines(item["scope"])
    if item["conditions"]:
        lines.append("Conditions (preserved; operator attestation is not evidence verification):")
        for idx, c in enumerate(item["conditions"], 1):
            lines.append("Condition " + str(idx) + ":")
            lines += display_lines(c)
    if item.get("source_check"):
        lines.append("Original conversation: " + item["source_check"])
    if item.get("evidence"):
        evidence = item["evidence"]
        lines.append("Source context (unconfirmed interpretation):")
        lines += display_lines(evidence["link"])
        for m in evidence["messages"]:
            snippet = m["content"][:240]
            if len(m["content"]) > 240:
                snippet += "… [preview truncated; /decisions show includes retained text]"
            lines.append(f"Source message #{m['id']} {m['role']} (untrusted):")
            lines += display_lines(snippet)
    if item.get("warning"):
        lines.append(item["warning"])
    chain = item.get("chain")
    if chain:
        if chain.get("state") == "broken":
            lines.append("WARNING: event hash chain verification FAILED at event "
                         + str(chain.get("first_bad_seq"))
                         + " — history may have been edited outside the operator console.")
        elif chain.get("state") == "ok":
            lines.append("Event chain: verified, head " + str(chain.get("head"))[:16]
                         + f" ({chain.get('chained', 0)} chained, {chain.get('pre_chain', 0)} pre-chain)")
        elif chain.get("state") in ("pre_chain", "not_started"):
            lines.append("Event chain: not started yet (pre-0.4.0 history); "
                         "chaining begins with the next operator event.")
    lines.append("Receipt: " + item["token"])
    if item["status"] == "proposed":
        lines.append("In a separate foreground terminal run `hermes decision-ledger` (fallback operator_console.py); at operator> type (PREVIEW ONLY): approve " + item["token"])
        lines.append("Inspect PREVIEW, then personally type confirm REVIEW_CODE in that same operator console. Slash-command mutations are refused unconditionally.")
        lines.append("Using 'replace OLD' retires OLD immediately, even while this decision is conditional.")
    return "\n".join(lines)



def _cli_setup(parser):
    # Deliberately no action arguments: confirmation is interactive-only,
    # two-step, in a foreground terminal. There is no argv approval path.
    parser.description = (
        "Approval ledger operator console. Interactive foreground terminal only: "
        "approve ID:DIGEST, inspect the exact preview, then personally type "
        "confirm REVIEW_CODE. Records what exactly was agreed; executes nothing.")


def _cli_handler(service):
    def handler(args=None, **_kwargs):
        # Reachable only by invoking the `hermes` binary in a terminal.
        # Host verification must confirm gateway/model surfaces cannot invoke
        # CLI subcommands; the confirmation boundary rests on that.
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Refusing: `hermes decision-ledger` requires a real interactive "
                  "foreground terminal; pipes and gateway invocation are not supported.",
                  file=sys.stderr)
            return 2
        import secrets
        from .operator import run_console
        # Fresh CLI process: nothing else has loaded the native reader yet.
        _ensure_native_reader()
        return run_console(
            service, "cli-" + secrets.token_hex(18), surface="cli",
            banner=[
                "Decision Ledger 0.4.0 — approval ledger operator console",
                "Foreground terminal session. Not a model tool; the model cannot approve.",
                "Same-user code can still bypass this console; no cryptographic human authentication.",
                "Final receipts require confirm REVIEW_CODE after inspecting the exact preview.",
            ])
    return handler


def _ensure_native_reader():
    """Make the host's session_search tool available to dispatch_tool.

    On a fresh CLI startup nothing has imported tools.session_search_tool
    yet, so dispatch_tool answers {"error": "Unknown tool: session_search"}
    and sourced approvals fail closed as "unavailable" (Codex host test,
    2026-12-19). Importing the host module registers the tool. Feature-
    detected and failure-isolated: hosts without it keep the fail-closed
    behavior, and plugin load never depends on it.
    """
    try:
        import importlib
        importlib.import_module("tools.session_search_tool")
        return True
    except Exception:
        return False


def register(ctx):
    # No DB creation or access to user files at import or registration time.
    # Storage resolves lazily on first use via Hermes profile storage, so
    # read-only or unmounted profile storage cannot fail plugin load.
    dispatch = getattr(ctx, "dispatch_tool", None)
    if not callable(dispatch):
        dispatch = None  # Sourced drafts then refuse rather than invent evidence.
    else:
        _ensure_native_reader()

    def ledger_factory():
        try:
            from plugins.plugin_storage import plugin_data_dir
            return Ledger(plugin_data_dir("decision-ledger") / "ledger.sqlite3")
        except ImportError:
            # Older hosts without plugin_storage: same profile-local path.
            from hermes_constants import get_hermes_home
            return Ledger(get_hermes_home() / "plugin-data" / "decision-ledger"
                          / "ledger.sqlite3")

    service = Service(ledger_factory, dispatch)
    ctx.register_tool(name="decision_ledger", toolset="decision_ledger", schema=SCHEMA,
                      handler=service.tool, description=SCHEMA["description"], emoji="🧾")
    ctx.register_command("decisions", service.command,
                         description="Approval receipts; slash surface is read-only and redacted, mutations refused unconditionally. Human approval: `hermes decision-ledger` foreground console",
                         args_hint="<list|show> ...")
    register_section = getattr(ctx, "register_system_prompt_section", None)
    if callable(register_section):
        try:
            register_section("decision-ledger", PROMPT, max_chars=2200)
        except Exception:
            log.warning("system prompt section registration failed; continuing")
    register_cli = getattr(ctx, "register_cli_command", None)
    if callable(register_cli):
        # Foreground confirmation surface (Hermes >= 0.8). Absent on older
        # Hermes, where the bundled operator_console.py remains the route.
        try:
            register_cli("decision-ledger",
                         "Approval ledger operator console (foreground terminal only)",
                         _cli_setup, _cli_handler(service))
        except Exception:
            log.warning("CLI command registration failed; standalone console remains")
