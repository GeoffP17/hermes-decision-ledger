"""Registration, CLI console surface, manifest and board API shape."""
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from decision_ledger.core import Ledger
from decision_ledger.operator import LocalOperator, run_console, split_command
from decision_ledger.plugin import Service, register
from test_ledger import Fixture

ROOT = Path(__file__).resolve().parents[1]


class FakeCtx:
    def __init__(self, with_cli=True, with_dispatch=True):
        self.tools = {}
        self.commands = {}
        self.cli_commands = {}
        self.sections = {}
        if with_dispatch:
            self.dispatch_tool = lambda name, args: "{}"
        if with_cli:
            self.register_cli_command = (
                lambda name, help_text, setup_fn, handler_fn:
                self.cli_commands.update({name: (help_text, setup_fn, handler_fn)}))

    def register_tool(self, **kw):
        self.tools[kw["name"]] = kw

    def register_command(self, name, handler, **kw):
        self.commands[name] = (handler, kw)

    def register_system_prompt_section(self, name, text, **kw):
        self.sections[name] = text


def fake_storage_module(directory):
    module = types.ModuleType("plugins.plugin_storage")
    module.plugin_data_dir = lambda name: Path(directory) / name
    package = types.ModuleType("plugins")
    package.plugin_storage = module
    return {"plugins": package, "plugins.plugin_storage": module}


class RegisterTests(unittest.TestCase):
    def test_register_wires_tool_command_section_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = FakeCtx()
            with mock.patch.dict(sys.modules, fake_storage_module(d)):
                register(ctx)
                self.assertIn("decision_ledger", ctx.tools)
                self.assertIn("decisions", ctx.commands)
                self.assertIn("decision-ledger", ctx.sections)
                self.assertIn("decision-ledger", ctx.cli_commands)
                # Lazy storage: nothing created at registration time.
                self.assertFalse((Path(d) / "decision-ledger").exists())
                out = json.loads(ctx.tools["decision_ledger"]["handler"](
                    {"action": "draft", "project": "demo", "topic": "t",
                     "scope": "Research only"}))
                self.assertTrue(out["ok"], out)
                self.assertTrue((Path(d) / "decision-ledger" / "ledger.sqlite3").exists())

    def test_register_ensures_native_reader_for_fresh_cli(self):
        # Codex host finding: fresh CLI startup had not imported
        # tools.session_search_tool, so dispatch_tool answered
        # "Unknown tool: session_search" and sourced approvals failed
        # closed. Registration must ensure the reader itself.
        imported = []
        package = types.ModuleType("tools")
        reader = types.ModuleType("tools.session_search_tool")
        from decision_ledger.plugin import _ensure_native_reader
        with mock.patch.dict(sys.modules,
                             {"tools": package,
                              "tools.session_search_tool": reader}):
            self.assertTrue(_ensure_native_reader())
        with tempfile.TemporaryDirectory() as d:
            ctx = FakeCtx()
            with mock.patch.dict(sys.modules, fake_storage_module(d)), \
                    mock.patch.dict(register.__globals__,
                                    {"_ensure_native_reader":
                                     lambda: imported.append(True)}):
                register(ctx)
            self.assertEqual(imported, [True])

    def test_fresh_process_sourced_confirm_without_reader_preload(self):
        # Cross-process regression (Codex): a fresh process where nothing
        # preloaded the native reader must still confirm a sourced
        # proposal, because register() ensures the reader itself.
        import subprocess
        script = '''
import json, sys
sys.path.insert(0, sys.argv[1])  # fake host root (tools package)
sys.path.insert(0, sys.argv[2])  # plugin root
from decision_ledger.core import Ledger
from decision_ledger.operator import LocalOperator
from decision_ledger.plugin import Service, register

class Ctx:
    def dispatch_tool(self, name, args):
        if "tools.session_search_tool" not in sys.modules:
            return json.dumps({"error": "Unknown tool: " + name})
        return json.dumps({"mode": "scroll", "session_id": "prior",
            "messages": [{"id": 1, "role": "user",
                          "content": "Research only.", "timestamp": 1}]})
    def register_tool(self, **kw): pass
    def register_command(self, name, handler, **kw): pass

ctx = Ctx()
register(ctx)
import tempfile, pathlib
ledger = Ledger(pathlib.Path(tempfile.mkdtemp()) / "ledger.sqlite3")
service = Service(ledger, dispatch=ctx.dispatch_tool)
out = json.loads(service.tool({"action": "draft", "project": "demo",
    "topic": "sourced", "scope": "Research only",
    "source_session": "prior", "source_message": 1}))
assert out["ok"], out
item = out["decision"]
operator = LocalOperator(service, "fresh", surface="cli")
preview = operator.run_command("approve " + item["token"])
code = preview.split("  confirm ", 1)[1].splitlines()[0].strip()
result = operator.run_command("confirm " + code)
assert "APPROVED" in result, result
print("FRESH-PROCESS-SOURCED-OK")
'''
        with tempfile.TemporaryDirectory() as d:
            host = Path(d) / "host"
            (host / "tools").mkdir(parents=True)
            (host / "tools" / "__init__.py").write_text("")
            (host / "tools" / "session_search_tool.py").write_text(
                "# fake native reader; import registers the tool\n")
            proc = subprocess.run(
                [sys.executable, "-c", script, str(host), str(ROOT)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            self.assertIn("FRESH-PROCESS-SOURCED-OK", proc.stdout)

    def test_register_without_cli_or_dispatch_still_loads(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = FakeCtx(with_cli=False, with_dispatch=False)
            with mock.patch.dict(sys.modules, fake_storage_module(d)):
                register(ctx)
            self.assertEqual(ctx.cli_commands, {})
            self.assertIn("decision_ledger", ctx.tools)

    def test_register_survives_broken_storage_until_first_use(self):
        module = types.ModuleType("plugins.plugin_storage")
        def boom(name):
            raise OSError("read-only profile storage")
        module.plugin_data_dir = boom
        package = types.ModuleType("plugins")
        package.plugin_storage = module
        ctx = FakeCtx()
        with mock.patch.dict(sys.modules,
                             {"plugins": package, "plugins.plugin_storage": module}):
            register(ctx)  # must not raise
            out = json.loads(ctx.tools["decision_ledger"]["handler"](
                {"action": "list"}))
            self.assertFalse(out["ok"])

    def test_cli_handler_refuses_non_tty(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = FakeCtx()
            with mock.patch.dict(sys.modules, fake_storage_module(d)):
                register(ctx)
            _, _, handler = ctx.cli_commands["decision-ledger"]
            with mock.patch.object(sys.stdin, "isatty", return_value=False):
                self.assertEqual(handler(None), 2)

    def test_cli_setup_declares_no_action_arguments(self):
        import argparse
        ctx = FakeCtx()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(sys.modules, fake_storage_module(d)):
                register(ctx)
        _, setup_fn, _ = ctx.cli_commands["decision-ledger"]
        parser = argparse.ArgumentParser(prog="hermes decision-ledger")
        setup_fn(parser)
        self.assertEqual(vars(parser.parse_args([])), {})
        with self.assertRaises(SystemExit):
            parser.parse_args(["approve", "x:y"])


class ConsoleTests(Fixture, unittest.TestCase):
    def _sourced_draft(self):
        messages = [{"id": 1, "role": "user", "content": "Research only.",
                     "timestamp": "2026-12-19T00:00:00Z"}]
        from decision_ledger.core import digest
        evidence = {"session_id": "prior", "message_id": 1, "messages": messages,
                    "digest": digest(messages), "link": "@session:prior",
                    "meaning": "snapshot"}
        return self.ledger.draft("demo", "sourced", "Research only", [], evidence)

    def test_standalone_refuses_sourced_cli_console_confirms(self):
        item = self._sourced_draft()
        standalone = LocalOperator(Service(self.ledger), "s1", surface="standalone")
        with self.assertRaisesRegex(Exception, "hermes decision-ledger"):
            standalone.run_command("approve " + item["token"])
        self.assertEqual(self.ledger.get(item["id"])["status"], "proposed")

        def dispatch(name, args):
            return json.dumps({"mode": "scroll", "session_id": "prior", "messages": [
                {"id": 1, "role": "user", "content": "Research only.",
                 "timestamp": "2026-12-19T00:00:00Z"}]})
        cli = LocalOperator(Service(self.ledger, dispatch=dispatch), "s2", surface="cli")
        preview = cli.run_command("approve " + item["token"])
        code = preview.split("  confirm ", 1)[1].splitlines()[0].strip()
        out = cli.run_command("confirm " + code)
        self.assertIn("APPROVED", out)
        self.assertEqual(self.ledger.get(item["id"])["status"], "approved")

    def test_standalone_sourced_withdrawals_without_reader(self):
        # Safe reject/revoke must not be trapped by a missing source reader,
        # even in the standalone console; approve/satisfy still refuse.
        def confirm(operator, raw):
            preview = operator.run_command(raw)
            code = preview.split("  confirm ", 1)[1].splitlines()[0].strip()
            return operator.run_command("confirm " + code)

        rejected = self._sourced_draft()
        standalone = LocalOperator(Service(self.ledger), "s1", surface="standalone")
        self.assertIn("REJECTED", confirm(standalone, "reject " + rejected["token"]))
        self.assertEqual(self.ledger.get(rejected["id"])["status"], "rejected")

        approved = self._sourced_draft()
        def dispatch(name, args):
            return json.dumps({"mode": "scroll", "session_id": "prior", "messages": [
                {"id": 1, "role": "user", "content": "Research only.",
                 "timestamp": "2026-12-19T00:00:00Z"}]})
        cli = LocalOperator(Service(self.ledger, dispatch=dispatch), "s2", surface="cli")
        self.assertIn("APPROVED", confirm(cli, "approve " + approved["token"]))
        standalone2 = LocalOperator(Service(self.ledger), "s3", surface="standalone")
        self.assertIn("REVOKED", confirm(standalone2, "revoke " + approved["token"]))
        self.assertEqual(self.ledger.get(approved["id"])["status"], "revoked")

    def test_run_console_loop_two_step(self):
        item = self.draft()
        answers = iter(["approve " + item["token"], None, "quit"])
        # Second answer is filled with the confirm code from captured output.
        captured = io.StringIO()
        state = {}
        def fake_input(prompt=""):
            value = next(answers)
            if value is None:
                text = captured.getvalue()
                code = text.rsplit("  confirm ", 1)[1].splitlines()[0].strip()
                state["code"] = code
                return "confirm " + code
            return value
        with mock.patch("builtins.input", fake_input), redirect_stdout(captured):
            rc = run_console(self.service, "test-session", surface="cli",
                             banner=["banner"])
        self.assertEqual(rc, 0)
        self.assertIn("NO RECEIPT STATE HAS CHANGED", captured.getvalue())
        self.assertEqual(self.ledger.get(item["id"])["status"], "approved")

    def test_split_command_windows_paths(self):
        words = split_command(r"satisfy abc:def checked C:\Users\op\notes.txt",
                              windows=True)
        self.assertEqual(words[-1], r"C:\Users\op\notes.txt")
        words = split_command('satisfy abc:def "two words"', windows=True)
        self.assertEqual(words[-1], "two words")


class ManifestAndBoardTests(unittest.TestCase):
    def test_manifest_fields(self):
        text = (ROOT / "plugin.yaml").read_text()
        self.assertIn("name: decision-ledger", text)
        self.assertIn('version: "0.4.0"', text)
        self.assertIn("requires_hermes:", text)
        self.assertIn("decision_ledger", text)
        self.assertIn("approval", text.lower())

    def test_desktop_pane_is_read_only(self):
        text = (ROOT / "desktop" / "plugin.js").read_text()
        self.assertIn("ctx.rest('/receipts", text)
        self.assertNotIn("method:", text)          # no non-GET rest calls
        self.assertNotIn("POST", text)
        self.assertIn("hermes decision-ledger", text)
        self.assertIn("area: 'panes'", text)

    def test_board_api_is_get_only_and_returns_chain(self):
        # Stub fastapi + hermes_constants; import the board module by path.
        routes = []
        class FakeRouter:
            def get(self, path):
                def deco(fn):
                    routes.append(("GET", path, fn))
                    return fn
                return deco
        fastapi = types.ModuleType("fastapi")
        fastapi.APIRouter = FakeRouter
        fastapi.HTTPException = type("HTTPException", (Exception,),
                                     {"__init__": lambda self, status_code, detail:
                                      setattr(self, "status_code", status_code)})
        fastapi.Query = lambda default, **kw: default
        constants = types.ModuleType("hermes_constants")
        with tempfile.TemporaryDirectory() as d:
            constants.get_hermes_home = lambda: Path(d)
            storage = types.ModuleType("plugins.plugin_storage")
            storage.plugin_data_dir = lambda name: Path(d) / "plugin-data" / name
            package = types.ModuleType("plugins")
            package.plugin_storage = storage
            ledger = Ledger(Path(d) / "plugin-data" / "decision-ledger" / "ledger.sqlite3")
            ledger.draft("demo", "t", "Research only", [])
            import importlib.util
            spec = importlib.util.spec_from_file_location(
                "board_api_under_test", ROOT / "dashboard" / "plugin_api.py")
            module = importlib.util.module_from_spec(spec)
            with mock.patch.dict(sys.modules, {
                    "fastapi": fastapi, "hermes_constants": constants,
                    "plugins": package, "plugins.plugin_storage": storage}):
                spec.loader.exec_module(module)
                page = module.receipts(0, 100)
            self.assertEqual([(m, p) for m, p, _ in routes], [("GET", "/receipts")])
            self.assertEqual(page["total"], 1)
            self.assertIn("chain", page)


if __name__ == "__main__":
    unittest.main()
