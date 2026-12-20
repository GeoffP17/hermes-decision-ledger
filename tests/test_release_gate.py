"""release_gate must not report a pass when the plugin is disabled,
or when the labeled integration was not actually exercised."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import release_gate

ROOT = Path(__file__).resolve().parents[1]


class ReleaseGateResultTests(unittest.TestCase):
    def test_disabled_plugin_is_inconclusive_not_passed(self):
        result = release_gate.result_for(False, "requires hermes >=0.19")
        self.assertEqual("inconclusive", result["release_gate"])
        self.assertFalse(result["plugin_enabled"])
        self.assertFalse(result["labeled_integration_exercised"])
        self.assertFalse(result["approval_without_context_refused"])

    def test_unlabeled_fallback_is_inconclusive_not_passed(self):
        result = release_gate.result_for(
            True, "handler rejected routing labels", labeled=False)
        self.assertEqual("inconclusive", result["release_gate"])
        self.assertTrue(result["plugin_enabled"])
        self.assertFalse(result["labeled_integration_exercised"])
        self.assertFalse(result["approval_without_context_refused"])

    def test_enabled_labeled_branch_passes(self):
        result = release_gate.result_for(True)
        self.assertEqual("passed", result["release_gate"])
        self.assertTrue(result["plugin_enabled"])
        self.assertTrue(result["labeled_integration_exercised"])
        self.assertTrue(result["approval_without_context_refused"])

    def test_actual_gate_exit_with_disabled_plugin(self):
        # Run the real script against a synthetic disabled PluginManager:
        # it must exit 2 and print the inconclusive verdict, never a pass.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "hermes_cli"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "plugins.py").write_text(
                "class _State:\n"
                "    enabled = False\n"
                "    error = 'requires hermes >=0.19'\n"
                "class PluginManager:\n"
                "    scope_key = 'test'\n"
                "    _plugins = {'decision-ledger': _State()}\n"
                "    def discover_and_load(self):\n"
                "        pass\n")
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tests" / "release_gate.py"),
                 str(root)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(2, proc.returncode, proc.stdout + proc.stderr)
            result = json.loads(proc.stdout)
            self.assertEqual("inconclusive", result["release_gate"])
            self.assertFalse(result["approval_without_context_refused"])


if __name__ == "__main__":
    unittest.main()
