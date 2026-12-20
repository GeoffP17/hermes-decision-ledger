"""release_gate must not report a pass when the plugin is disabled."""
import unittest

import release_gate


class ReleaseGateResultTests(unittest.TestCase):
    def test_disabled_plugin_is_inconclusive_not_passed(self):
        result = release_gate.result_for(False, "requires hermes >=0.19")
        self.assertEqual("inconclusive", result["release_gate"])
        self.assertFalse(result["plugin_enabled"])
        self.assertFalse(result["approval_without_context_refused"])

    def test_enabled_branch_passes(self):
        result = release_gate.result_for(True)
        self.assertEqual("passed", result["release_gate"])
        self.assertTrue(result["plugin_enabled"])
        self.assertTrue(result["approval_without_context_refused"])


if __name__ == "__main__":
    unittest.main()
