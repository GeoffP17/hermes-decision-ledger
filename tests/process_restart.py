"""Real Hermes plugin in separate Python processes; synthetic, disposable data only.

0.4.0 note: HOST-ONLY script. SessionDB seeding may need host adaptation on
Hermes 1.x (see native_smoke.py header). Slash dispatch with injected
platform="cli", source=None labels must refuse (foreground-console
exclusivity); confirmation happens in the operator protocol in the seed
process, and later processes only read the preserved receipt.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def worker(root, mode, pid=None):
    sys.path.insert(0, root)
    from hermes_cli.plugins import PluginManager
    from hermes_cli.plugin_command_dispatch import invoke_plugin_command
    try:
        from hermes_state import SessionDB
    except ImportError as error:
        raise SystemExit(
            "HOST ADAPTATION NEEDED: hermes_state.SessionDB unavailable on this "
            "Hermes. Seed via the host's supported session API. Error: " + str(error))
    # Deliberately no session_search_tool preload: the plugin must
    # ensure the native reader itself on fresh startup (Codex finding).
    from tools.registry import registry
    if mode == "seed":
        db = SessionDB(Path(os.environ["HERMES_HOME"]) / "state.db")
        db.create_session("prior", source="cli")
        db.append_message("prior", "assistant", "Research only?")
        anchor = db.append_message("prior", "user", "Research only. Do not implement.")
        db.close()
    manager = PluginManager()
    manager.discover_and_load()
    state = manager._plugins["decision-ledger"]
    assert state.enabled, state.error
    def call(args):
        result = json.loads(registry.dispatch("decision_ledger", args, scope=manager.scope_key))
        assert result["ok"], result
        return result["decision"]
    if mode == "seed":
        item = call(dict(action="draft", project="restart", topic="scope", scope="Research only; no implementation",
                         source_session="prior", source_message=anchor))
        # Injected trusted labels must not approve through the slash handler.
        output = invoke_plugin_command(manager._plugin_commands["decisions"]["handler"],
                     "approve " + item["token"], source=None, platform="cli", session_id="test")
        assert "foreground operator console" in output, output
        assert call(dict(action="show", id=item["id"]))["status"] == "proposed"
        # Foreground operator protocol confirms in this same process; a
        # preview cannot be confirmed by a later process/session.
        sys.path.insert(0, str(Path(os.environ["HERMES_HOME"]) / "plugins" / "decision-ledger"))
        from decision_ledger.core import Ledger
        from decision_ledger.operator import LocalOperator
        from decision_ledger.plugin import Service
        service = Service(
            Ledger(Path(os.environ["HERMES_HOME"]) / "plugin-data" / "decision-ledger" / "ledger.sqlite3"),
            dispatch=lambda name, args: registry.dispatch(name, args, scope=manager.scope_key))
        console = LocalOperator(service, "operator-one", surface="cli")
        preview = console.run_command("approve " + item["token"])
        match = re.search(r"^  confirm (\S+)$", preview, re.M)
        assert match, preview
        assert call(dict(action="show", id=item["id"]))["status"] == "proposed"
        confirmed = console.run_command("confirm " + match.group(1))
        assert "[APPROVED]" in confirmed, confirmed
        print("RESULT:" + json.dumps({"id": item["id"], "confirmed": True}))
        return
    else:
        item = call(dict(action="show", id=pid))
        print("RESULT:" + json.dumps(item))
        return


def main():
    if sys.argv[1] == "--worker":
        worker(*sys.argv[2:])
        return
    root = str(Path(sys.argv[1]).resolve())
    plugin = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="ledger-process-test-") as directory:
        home = Path(directory)
        shutil.copytree(plugin, home / "plugins" / "decision-ledger",
                        ignore=shutil.ignore_patterns(".git", "__pycache__", "artifacts"))
        (home / "config.yaml").write_text("plugins:\n  enabled:\n    - decision-ledger\n")
        env = {**os.environ, "HERMES_HOME": str(home)}
        def run(mode, pid=None):
            cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", root, mode]
            if pid:
                cmd.append(pid)
            r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
            assert r.returncode == 0, r.stderr + r.stdout
            return json.loads(next(l[7:] for l in r.stdout.splitlines() if l.startswith("RESULT:")))
        initial = run("seed")
        assert initial["confirmed"]
        first = run("read", initial["id"])
        second = run("read", initial["id"])
        assert first["status"] == second["status"] == "approved"
        assert first["events"] == second["events"]
        assert second["source_check"] == "unchanged"
        (home / "state.db").rename(home / "removed-source.db")
        third = run("read", first["id"])
        assert third["status"] == "approved"  # receipt survives; missing source is disclosed
        assert third["events"] == first["events"]
        assert third["source_check"] == "unavailable", third
        assert "cannot currently be verified" in third["warning"]
        assert not (home / "state.db").exists(), "reader must not manufacture missing history"
        print(json.dumps({"process_restart": "passed", "distinct_processes": 4,
              "receipt_and_history_preserved": True, "missing_source_warned": True,
              "missing_history_not_recreated": True, "model_calls": 0}, indent=2))


if __name__ == "__main__":
    main()
