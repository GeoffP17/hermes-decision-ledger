"""Slash-surface routing: labels are claims; mutations refused, reads redacted.

These tests deliberately do NOT hardcode a trusted identity as proof of
anything about the live host. They assert the handler's behavior for each
label combination the host might present, including local-looking ones.
"""
import unittest

from test_ledger import Fixture

UNTRUSTED = [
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
    def test_mutations_refused_on_every_untrusted_label_set(self):
        item = self.draft()
        for platform, source, sid in UNTRUSTED:
            for action in ("approve", "reject", "revoke", "satisfy", "review"):
                out = self.service.command(f"{action} {item['token']}",
                                           platform=platform, source=source,
                                           session_id=sid)
                self.assertIn("require the local", out, (platform, action))
            for action in ("confirm CODE", "cancel CODE"):
                out = self.service.command(action, platform=platform,
                                           source=source, session_id=sid)
                self.assertIn("require the local", out, (platform, action))
        current = self.ledger.get(item["id"])
        self.assertEqual(current["status"], "proposed")
        self.assertEqual(current["events"], [])

    def test_reads_redacted_on_untrusted_surfaces(self):
        item = self.approve(self.draft())
        for platform, source, sid in UNTRUSTED:
            listing = self.service.command("list demo", platform=platform,
                                           source=source, session_id=sid)
            self.assertNotIn("Research deployment options only", listing, platform)
            self.assertIn("APPROVED", listing, platform)
            self.assertIn(item["token"], listing, platform)
            shown = self.service.command("show " + item["id"], platform=platform,
                                         source=source, session_id=sid)
            self.assertNotIn("Research deployment options only", shown, platform)
            self.assertIn("redacted", shown, platform)

    def test_reads_full_on_trusted_cli(self):
        item = self.approve(self.draft())
        listing = self.service.command("list demo", platform="cli", session_id="s")
        self.assertIn("Research deployment options only", listing)
        shown = self.service.command("show " + item["id"], platform="cli", session_id="s")
        self.assertIn("Research deployment options only", shown)
        self.assertIn("Evidence and receipt history", shown)

    def test_extra_context_kwargs_tolerated(self):
        item = self.draft()
        out = self.service.command("list demo", platform="cli", session_id="s",
                                   session_key="k", user_id="u", thread_id="t",
                                   future_field={"nested": True})
        self.assertIn("Research deployment options only", out)
        out = self.service.command("approve " + item["token"], platform="telegram",
                                   source={"sender_id": "o"}, session_id="s",
                                   brand_new_kwarg=object())
        self.assertIn("require the local", out)

    def test_refusals_logged_without_scope_or_token(self):
        item = self.draft()
        with self.assertLogs("decision_ledger", level="WARNING") as logs:
            self.service.command("approve " + item["token"], platform="telegram",
                                 source={"sender_id": "owner"}, session_id="s")
        joined = "\n".join(logs.output)
        self.assertIn("refused /decisions approve", joined)
        self.assertNotIn(item["token"], joined)
        self.assertNotIn("Research deployment", joined)


if __name__ == "__main__":
    unittest.main()
