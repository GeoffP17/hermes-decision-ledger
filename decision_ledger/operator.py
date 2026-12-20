"""Foreground operator logic shared by both confirmation surfaces.

Two entry points use this class, and only these two:

- ``hermes decision-ledger`` (registered via ``ctx.register_cli_command``):
  in-process, so native session evidence can be re-verified before confirm.
- ``operator_console.py`` (standalone fallback): no Hermes imports, no native
  session reader, so sourced proposals are refused there rather than
  confirmed against an unverifiable snapshot.

Neither surface is registered as a model tool or gateway command. The caller
must establish a verified local foreground terminal before constructing this;
the class itself only enforces the two-step preview/confirm protocol bound to
one operator session.
"""
from __future__ import annotations

import os
import shlex

from .core import LedgerError

COMMANDS_HELP = """Commands (at operator> prompt):
  list [PROJECT [TOPIC]]
  show ID
  approve ID:DIGEST [replace OLD_ID:OLD_DIGEST]
  reject ID:DIGEST
  revoke ID:DIGEST
  satisfy ID:DIGEST EVIDENCE_NOTE_FOR_ALL_CONDITIONS
  confirm REVIEW_CODE     (only after inspecting exact PREVIEW)
  cancel REVIEW_CODE
  help
  quit

Every state change is a TWO-STEP review then confirmation in the SAME terminal session.
This tool records operator intent; it does not run deployments or prove a human identity.
Untrusted proposed text is escaped/indented before display.
"""


def split_command(raw, windows=None):
    """Split one operator command line without mangling Windows paths.

    POSIX shlex treats backslash as an escape, which corrupts Windows paths
    in satisfy notes. On Windows, split without POSIX processing and strip
    one layer of surrounding quotes per token.
    """
    if os.name == "nt" if windows is None else windows:
        words = shlex.split(raw, posix=False)
        cleaned = []
        for word in words:
            if len(word) >= 2 and word[0] == word[-1] and word[0] in "\"'":
                word = word[1:-1]
            cleaned.append(word)
        return cleaned
    return shlex.split(raw)


class LocalOperator:
    """Two-step preview/confirm protocol bound to one foreground session."""

    def __init__(self, service, session_id, surface="standalone"):
        self.service = service
        self.ledger = service.ledger
        self.session_id = session_id
        self.surface = surface
        self.active_code = None

    def run_command(self, raw):
        from .plugin import card
        words = split_command(raw)
        if not words:
            return ""
        action = words.pop(0).lower()
        if action in ("quit", "exit"):
            if words:
                raise LedgerError("quit accepts no arguments")
            return None
        if action == "help":
            return COMMANDS_HELP
        if action == "list" and len(words) <= 2:
            response = self.ledger.list(*(words + [None] * (2 - len(words))))
            lines = [f"Registered decisions ({response['total']} total; historical completeness unknown):"]
            lines.extend(card(self.service.view(item, chain=response.get("chain")))
                         for item in response["decisions"])
            return "\n\n".join(lines)
        if action == "show" and len(words) == 1:
            return card(self.service.view(self.ledger.get(words[0].split(":", 1)[0])))
        if action == "cancel" and len(words) == 1:
            if self.active_code != words[0]:
                raise LedgerError("refusing: only this terminal session's current preview can be canceled")
            changed = self.ledger.cancel_review(words[0], self.session_id)
            self.active_code = None
            return "Review canceled; no decision changed." if changed else "No matching pending review."
        if action == "confirm" and len(words) == 1:
            if self.active_code != words[0]:
                raise LedgerError("refusing: only the preview shown in this foreground terminal can be confirmed")
            # Explicit separate terminal input; re-checks preview, event
            # revision, token, nonce and TTL in SQLite before committing.
            result = self.service._confirm(words[0], self.session_id)
            self.active_code = None
            return result + "\nDecision state updated by local operator terminal."
        if action not in ("approve", "reject", "revoke", "satisfy") or not words:
            raise LedgerError("Unrecognized or incomplete command. Enter ONE command line only; type help for the command list.")
        token = words.pop(0)
        replace = note = None
        if action == "approve" and words:
            if len(words) != 2 or words[0] != "replace":
                raise LedgerError("usage: approve NEW_TOKEN replace OLD_TOKEN")
            replace = words[1]
        elif action == "satisfy":
            note = " ".join(words)
            if not note.strip():
                raise LedgerError("satisfy requires an evidence note")
        elif words:
            raise LedgerError("unexpected trailing words")
        item = self.ledger.get(token.split(":", 1)[0])
        if item.get("evidence") and not self.service.dispatch \
                and action in ("approve", "satisfy"):
            # No native session reader on this surface: never accept a sourced
            # approval/attestation when the original exchange cannot be
            # re-verified. The in-process `hermes decision-ledger` console
            # has dispatch and verifies the snapshot during preview instead.
            # Reject/revoke are safe withdrawals and remain available here:
            # missing evidence must never trap a decision in force.
            raise LedgerError(
                "refusing sourced decision: original conversation cannot be verified "
                "in the standalone console; use `hermes decision-ledger` in a foreground terminal")
        code, preview = self.service._prepare(token, action, self.session_id, raw, replace, note)
        self.active_code = code
        return (preview + "\n\nOperator: use ONLY the exact confirm/cancel commands below in this same session.\n"
                + "\n--- NO RECEIPT STATE HAS CHANGED ---\n"
                "Inspect the exact scope, exclusions, conditions and any replacement above.\n"
                "Type CONFIRM ONLY IF YOU INTEND TO RECORD THIS DECISION:\n"
                "  confirm " + code + "\n"
                "Or type:\n  cancel " + code + "\n"
                "Expires in 15 minutes; review is bound to this terminal session.")


def _emit(text):
    """Print operator output; an encoding failure must never turn a
    committed confirmation into a reported refusal."""
    try:
        print(text)
    except (UnicodeEncodeError, OSError):
        try:
            print(text.encode("ascii", "replace").decode("ascii"))
        except OSError:
            pass


def run_console(service, session_id, surface="cli", banner=()):
    """Interactive foreground loop shared by both operator surfaces.

    The caller has already established terminal trust (TTY/foreground/owner
    checks appropriate to the surface). Returns a process exit code.
    """
    import sqlite3
    import sys

    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    operator = LocalOperator(service, session_id, surface=surface)
    for line in banner:
        _emit(line)
    _emit(COMMANDS_HELP)
    _emit("Paste exactly ONE command line at a time; never paste terminal output or multiple commands.")
    try:
        while True:
            try:
                line = input("operator> ")
            except (KeyboardInterrupt, EOFError):
                _emit("\nExiting; no pending decision is automatically confirmed.")
                return 0
            try:
                result = operator.run_command(line)
            except (ValueError, TypeError, KeyError, sqlite3.Error, OSError, RuntimeError) as exc:
                _emit("REFUSED: " + str(exc))
                continue
            if result is None:
                _emit("Exiting operator console.")
                return 0
            if result:
                _emit(result)
    finally:
        if operator.active_code:
            try:
                operator.ledger.cancel_review(operator.active_code, operator.session_id)
            except Exception:
                pass
