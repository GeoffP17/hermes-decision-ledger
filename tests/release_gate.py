"""Negative integration: slash mutations cannot record approval.

The handler refuses every mutation whatever routing labels are supplied
(including platform="cli", source=None — Codex's bypass labels), and reads
are redacted. HOST-ONLY; private manager internals may need host adaptation.

A disabled plugin is NOT a pass: if the enabled branch did not run, the
result is inconclusive and approval_without_context_refused stays false.
Likewise, if the handler cannot accept routing labels, the labeled
integration was not exercised: no unlabeled retry may establish success.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path


def result_for(enabled, error="", labeled=True):
    """Release-gate verdict; only an exercised labeled branch can pass."""
    if not enabled:
        return {"release_gate": "inconclusive",
                "plugin_enabled": False,
                "labeled_integration_exercised": False,
                "approval_without_context_refused": False,
                "error": error or "plugin disabled; enabled branch not exercised"}
    if not labeled:
        return {"release_gate": "inconclusive",
                "plugin_enabled": True,
                "labeled_integration_exercised": False,
                "approval_without_context_refused": False,
                "error": error or "handler does not accept routing labels; "
                                  "labeled integration not exercised"}
    return {"release_gate": "passed",
            "plugin_enabled": True,
            "labeled_integration_exercised": True,
            "approval_without_context_refused": True}


def main():
    root = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(root))
    plugin = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="ledger-old-release-") as directory:
        home = Path(directory)
        os.environ["HERMES_HOME"] = str(home)
        shutil.copytree(plugin, home / "plugins" / "decision-ledger",
                        ignore=shutil.ignore_patterns(".git", "__pycache__", "artifacts"))
        (home / "config.yaml").write_text("plugins:\n  enabled:\n    - decision-ledger\n")
        from hermes_cli.plugins import PluginManager
        manager = PluginManager()
        manager.discover_and_load()
        state = manager._plugins.get("decision-ledger")
        assert state, "plugin not discovered"
        if not state.enabled:
            # Version-mismatch/disabled branch: nothing was exercised, so
            # reporting approval refusal here would be a false positive.
            print(json.dumps(result_for(False, getattr(state, "error", "")), indent=2))
            return 2
        from tools.registry import registry
        raw = registry.dispatch("decision_ledger", dict(action="draft", project="legacy", topic="test", scope="Research only"), scope=manager.scope_key)
        item = json.loads(raw)["decision"]
        handler = manager._plugin_commands["decisions"]["handler"]
        # No context, and Codex's injected trusted labels: both must refuse.
        # If the handler cannot accept labels, that is inconclusive — an
        # unlabeled retry must never establish labeled integration success.
        for kwargs in ({}, {"platform": "cli", "source": None, "session_id": "test"}):
            try:
                out = handler("approve " + item["token"], **kwargs)
            except TypeError as exc:
                print(json.dumps(result_for(
                    True, "handler rejected routing labels: " + str(exc),
                    labeled=False), indent=2))
                return 2
            assert "foreground operator console" in out, out
            assert "[APPROVED]" not in out and "[CONDITIONAL]" not in out, out
        listing = handler("list legacy")
        assert "Research only" not in listing, listing  # redacted read
        assert "PROPOSED" in listing, listing
        current = json.loads(registry.dispatch("decision_ledger", dict(action="show", id=item["id"]), scope=manager.scope_key))["decision"]
        assert current["status"] == "proposed" and current["events"] == []
        print(json.dumps(result_for(True), indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
