"""Event hash chain (0.4.0): verification, tamper detection, migration."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from decision_ledger.core import Ledger, canonical
from decision_ledger.reader import ReceiptReader
from test_ledger import Fixture


class ChainTests(Fixture, unittest.TestCase):
    def test_chain_ok_after_approve_and_revoke(self):
        item = self.approve(self.draft())
        self.assertEqual(item["chain"]["state"], "ok")
        self.assertEqual(item["chain"]["chained"], 1)
        self.assertEqual(item["chain"]["pre_chain"], 0)
        self.assertTrue(item["chain"]["head"])
        self.command("revoke", item)
        status = self.ledger.chain_status()
        self.assertEqual(status["state"], "ok")
        self.assertEqual(status["chained"], 2)
        page = ReceiptReader(self.path).page()
        self.assertEqual(page["chain"]["state"], "ok")
        self.assertEqual(page["chain"]["head"], status["head"])

    def test_empty_and_draft_only_states(self):
        self.assertEqual(self.ledger.chain_status()["state"], "empty")
        self.draft()
        self.assertEqual(self.ledger.chain_status()["state"], "empty")

    def test_partial_edit_detected(self):
        item = self.approve(self.draft())
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE events SET data=? WHERE action='approve'",
                       (canonical({"session_id": "x", "command": "approve forged",
                                   "actor": "local_operator", "note": None,
                                   "replaces": None}),))
        status = self.ledger.chain_status()
        self.assertEqual(status["state"], "broken")
        self.assertEqual(status["first_bad_seq"], 1)
        # Failure is surfaced on read, not hidden and not a refusal to read.
        self.assertEqual(self.ledger.get(item["id"])["chain"]["state"], "broken")

    def test_inserted_event_detected(self):
        item = self.approve(self.draft())
        with sqlite3.connect(self.path) as db:
            db.execute(
                "INSERT INTO events(proposal_id,action,data,created_at,prev_digest,chain_digest) "
                "VALUES (?,?,?,?,?,?)",
                (item["id"], "revoke", canonical({"command": "forged"}),
                 "2026-12-19T00:00:00+00:00", "0" * 64, "1" * 64))
        self.assertEqual(self.ledger.chain_status()["state"], "broken")

    def test_deleted_event_detected(self):
        first = self.approve(self.draft(topic="one"))
        second = self.approve(self.draft(topic="two"))
        self.assertEqual(self.ledger.chain_status()["chained"], 2)
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM events WHERE proposal_id=?", (first["id"],))
        self.assertEqual(self.ledger.chain_status()["state"], "broken")

    def test_reordered_events_detected(self):
        self.approve(self.draft(topic="one"))
        self.approve(self.draft(topic="two"))
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE events SET seq=-seq")
            db.execute("UPDATE events SET seq=CASE WHEN seq=-1 THEN 2 WHEN seq=-2 THEN 1 END")
        self.assertEqual(self.ledger.chain_status()["state"], "broken")

    def test_replacement_events_chained(self):
        old = self.approve(self.draft())
        new = self.draft("Implement it now")
        self.command("approve", new, "replace " + old["token"])
        status = self.ledger.chain_status()
        self.assertEqual(status["state"], "ok")
        self.assertEqual(status["chained"], 3)  # approve, supersede, approve


class MigrationTests(unittest.TestCase):
    def _legacy_db(self, path):
        """Build a pre-0.4.0 database: no chain columns, one approve event."""
        ledger = Ledger(path)
        item = ledger.draft("demo", "deployment", "Research only", [])
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE events DROP COLUMN prev_digest")
            db.execute("ALTER TABLE events DROP COLUMN chain_digest")
            db.execute(
                "INSERT INTO events(proposal_id,action,data,created_at) VALUES (?,?,?,?)",
                (item["id"], "approve",
                 canonical({"session_id": "old", "command": "approve x",
                            "actor": "local_operator", "note": None, "replaces": None}),
                 "2026-11-10T00:00:00+00:00"))
        return item

    def test_reader_reports_not_started_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ledger.sqlite3"
            self._legacy_db(path)
            before = path.read_bytes()
            page = ReceiptReader(path).page()
            self.assertEqual(page["chain"]["state"], "not_started")
            self.assertEqual(page["chain"]["pre_chain"], 1)
            self.assertEqual(path.read_bytes(), before)

    def test_migration_anchors_pre_chain_history(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ledger.sqlite3"
            item = self._legacy_db(path)
            ledger = Ledger(path)
            self.assertEqual(ledger.chain_status()["state"], "pre_chain")
            # Next operator event starts the chain, anchored to legacy history.
            service_item = ledger.draft("demo", "other", "More research", [])
            ledger.transition(service_item["token"], "approve",
                              session_id="op", command="approve y")
            status = ledger.chain_status()
            self.assertEqual(status["state"], "ok")
            self.assertEqual(status["pre_chain"], 1)
            self.assertEqual(status["chained"], 1)
            # Editing pre-chain history after anchoring breaks verification.
            with sqlite3.connect(path) as db:
                db.execute("UPDATE events SET data=? WHERE chain_digest IS NULL",
                           (canonical({"command": "rewritten"}),))
            self.assertEqual(ledger.chain_status()["state"], "broken")
            self.assertEqual(ledger.get(item["id"])["status"], "approved")
