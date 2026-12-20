"""Slash-surface routing: labels are claims; handler refuses all mutations.

Codex reproduced a committed approval by injecting platform="cli",
source=None, session_id="test" into Service.command. Foreground-console
exclusivity is therefore enforced in the handler itself: no label set —
including the formerly "trusted" one — can mutate or read full scope.
"""
import unittest

from test_ledger import Fixture

LABELS = [
    ("cli", None, "test"),       # Codex bypass labels
    ("cli", None, "operator"),
    ("telegram", {"sender_id": "owner"}, "s"),
    ("desktop", None, "s"),
    ("local", {"platform": "local"}, "s"),
    ("gateway", None, "s"),
    ("", None, "s"),
    ("cli", {}, "s"),
    ("cli", None, ""),
    ("tui", None, "s"),
    ("acp", None, "s"),
]


class RoutingTests(Fixture, unittest.TestCase):
    def test_mutations_refused_on_every_label_set(self):
        item = self.draft(conditions=["tests pass"])
        for platform, source, sid in LABELS:
            for action in ("approve", "reject", "revoke", "satisfy", "review"):
                out = self.service.command(f"{action} {item['token']}",
                                           platform=platform, source=source,
                                           session_id=sid)
                self.assertIn("foreground operator console", out, (platform, action))
                self.assertNotIn("[APPROVED]", out)
                self.assertNotIn("[CONDITIONAL]", out)
            for action in ("confirm CODE", "cancel CODE"):
                out = self.service.command(action, platform=platform,
                                           source=source, session_id=sid)
                self.assertIn("foreground operator console", out, (platform, action))
        current = self.ledger.get(item["id"])
        self.assertEqual(current["status"], "proposed")
        self.assertEqual(current["events"], [])

    def test_reads_redacted_on_every_label_set(self):
        item = self.approve(self.draft())
        for platform, source, sid in LABELS:
            listing = self.service.command("list demo", platform=platform,
                                           source=source, session_id=sid)
            self.assertNotIn("Research deployment options only", listing, platform)
            self.assertIn("APPROVED", listing, platform)
            self.assertIn(item["token"], listing, platform)
            shown = self.service.command("show " + item["id"], platform=platform,
                                         source=source, session_id=sid)
            self.assertNotIn("Research deployment options only", shown, platform)
            self.assertIn("redacted", shown, platform)

    def test_extra_context_kwargs_tolerated(self):
        item = self.draft()
        out = self.service.command("list demo", platform="cli", session_id="s",
                                   session_key="k", user_id="u", thread_id="t",
                                   future_field={"nested": True})
        self.assertIn("PROPOSED", out)
        self.assertNotIn("Research deployment options only", out)
        out = self.service.command("approve " + item["token"], platform="cli",
                                   source=None, session_id="test",
                                   brand_new_kwarg=object())
        self.assertIn("foreground operator console", out)
        self.assertEqual("proposed", self.ledger.get(item["id"])["status"])

    def test_refusals_logged_without_scope_or_token(self):
        item = self.draft()
        with self.assertLogs("decision_ledger", level="WARNING") as logs:
            self.service.command("approve " + item["token"], platform="cli",
                                 source=None, session_id="test")
        joined = "\n".join(logs.output)
        self.assertIn("refused /decisions approve", joined)
        self.assertNotIn(item["token"], joined)
        self.assertNotIn("Research deployment", joined)


if __name__ == "__main__":
    unittest.main()
