"""Small transactional ledger. Interpretation is never promoted by model tool calls.

The local process and filesystem are trusted. Payload hashes detect accidental
changes. Since 0.4.0, operator events also form a hash chain: each event digest
covers the previous head plus the event content, so partial edits, inserted
events and reordering are detectable on read. Neither mechanism is a signature:
a same-user writer who can edit SQLite can recompute the whole chain. They raise
the cost of forgery and catch partial tampering; they do not defend against
another process with write access to the database.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class LedgerError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def text(value, name, limit=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise LedgerError(f"{name} must be nonempty text, at most {limit} characters")
    if any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise LedgerError(f"{name} contains control characters")
    return value.strip()


def key(value, name):
    value = text(value, name, 100)
    if not all(c.isascii() and (c.isalnum() or c in "-_.") for c in value):
        raise LedgerError(f"{name} must contain only ASCII letters, numbers, -, _ or .")
    return value.lower()


GENESIS = hashlib.sha256(b"decision-ledger:event-chain:v1").hexdigest()


class Ledger:
    def __init__(self, path):
        # No filesystem access at construction: plugin load must not fail on
        # read-only storage. Setup happens lazily on first connect().
        self.path = Path(path)
        self._ready = False

    def _ensure(self):
        if self._ready:
            return
        parent = self.path.parent
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            # Tighten an existing data directory too, not only a fresh one.
            # This directory is dedicated to this plugin's profile data.
            try:
                os.chmod(parent, 0o700)
            except OSError:
                pass
        # Do not follow an existing symlink; this is hygiene, not hostile-host isolation.
        if self.path.is_symlink():
            raise LedgerError("ledger path must not be a symlink")
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        self._tighten_files()
        with self._raw_connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
              INSERT OR IGNORE INTO metadata VALUES ('schema', '1');
              CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY, project TEXT NOT NULL, topic TEXT NOT NULL,
                payload TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id TEXT NOT NULL,
                action TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL,
                prev_digest TEXT, chain_digest TEXT,
                FOREIGN KEY(proposal_id) REFERENCES proposals(id));
              CREATE TABLE IF NOT EXISTS pending_reviews (
                nonce TEXT PRIMARY KEY, proposal_id TEXT NOT NULL,
                token TEXT NOT NULL, action TEXT NOT NULL,
                session_id TEXT NOT NULL, command TEXT NOT NULL,
                replace_token TEXT, note TEXT, preview_digest TEXT NOT NULL,
                event_revision INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                FOREIGN KEY(proposal_id) REFERENCES proposals(id));
            """)
            if db.execute("SELECT value FROM metadata WHERE key='schema'").fetchone()[0] != "1":
                raise LedgerError("unsupported ledger schema; refusing to guess")
            # 0.4.0 migration: event hash-chain columns. Existing events keep
            # NULL digests (pre-chain history, never rewritten); the first
            # chained event anchors to a digest of that history. See
            # _chain_anchor(). Idempotent; safe on every startup.
            columns = {row[1] for row in db.execute("PRAGMA table_info(events)")}
            if "prev_digest" not in columns:
                db.execute("ALTER TABLE events ADD COLUMN prev_digest TEXT")
            if "chain_digest" not in columns:
                db.execute("ALTER TABLE events ADD COLUMN chain_digest TEXT")
            db.commit()
        self._ready = True

    def _tighten_files(self):
        if os.name != "posix":
            return
        for suffix in ("", "-journal", "-wal", "-shm"):
            candidate = Path(str(self.path) + suffix)
            try:
                if candidate.exists() and not candidate.is_symlink():
                    os.chmod(candidate, 0o600)
            except OSError:
                pass

    @contextmanager
    def _raw_connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def connect(self, write=False):
        self._ensure()
        with self._raw_connect() as db:
            try:
                # Explicit transaction either way: one consistent snapshot
                # for reads, immediate write lock for mutations.
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                if write:
                    self._tighten_files()

    # -- Event hash chain (0.4.0) -------------------------------------------
    # Each chained event's digest covers the previous head plus its own
    # content. Pre-0.4.0 events keep NULL digests and form a prefix; the
    # first chained event anchors to a digest of that prefix, so deleting or
    # editing pre-chain history after upgrade also breaks verification.
    # A same-user writer can recompute the entire chain; this detects
    # partial edits, insertions and reordering, not wholesale forgery.

    @staticmethod
    def _chain_columns(db):
        return {row[1] for row in db.execute("PRAGMA table_info(events)")}

    def _chain_anchor(self, db):
        rows = db.execute(
            "SELECT seq, proposal_id, action, data, created_at FROM events "
            "WHERE chain_digest IS NULL ORDER BY seq").fetchall()
        if not rows:
            return GENESIS
        return digest({"pre_chain": [[r[0], r[1], r[2], r[3], r[4]] for r in rows]})

    @staticmethod
    def _event_digest(prev, proposal_id, action, data, created_at):
        return digest({"prev": prev, "proposal_id": proposal_id, "action": action,
                       "data": data, "created_at": created_at})

    def _append_event(self, db, proposal_id, action, data):
        """Insert one chained event. Caller holds the write transaction."""
        last = db.execute(
            "SELECT chain_digest FROM events WHERE chain_digest IS NOT NULL "
            "ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last[0] if last else self._chain_anchor(db)
        created = now()
        chain = self._event_digest(prev, proposal_id, action, data, created)
        db.execute(
            "INSERT INTO events(proposal_id,action,data,created_at,prev_digest,chain_digest) "
            "VALUES (?,?,?,?,?,?)",
            (proposal_id, action, canonical(data), created, prev, chain))
        return chain

    def _verify_chain(self, db):
        if "chain_digest" not in self._chain_columns(db):
            total = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            return {"state": "not_started", "head": None, "chained": 0,
                    "pre_chain": total, "first_bad_seq": None}
        rows = db.execute(
            "SELECT seq, proposal_id, action, data, created_at, prev_digest, chain_digest "
            "FROM events ORDER BY seq").fetchall()
        pre = [r for r in rows if r["chain_digest"] is None]
        chained = [r for r in rows if r["chain_digest"] is not None]
        if chained and pre and pre[-1]["seq"] > chained[0]["seq"]:
            return {"state": "broken", "head": chained[-1]["chain_digest"],
                    "chained": len(chained), "pre_chain": len(pre),
                    "first_bad_seq": next(r["seq"] for r in pre if r["seq"] > chained[0]["seq"])}
        if not chained:
            state = "pre_chain" if pre else "empty"
            return {"state": state, "head": None, "chained": 0,
                    "pre_chain": len(pre), "first_bad_seq": None}
        expected = self._chain_anchor(db) if pre else GENESIS
        for r in chained:
            try:
                data = json.loads(r["data"])
            except (ValueError, TypeError):
                data = None
            want = self._event_digest(r["prev_digest"], r["proposal_id"],
                                      r["action"], data, r["created_at"])
            if r["prev_digest"] != expected or r["chain_digest"] != want:
                return {"state": "broken", "head": chained[-1]["chain_digest"],
                        "chained": len(chained), "pre_chain": len(pre),
                        "first_bad_seq": r["seq"]}
            expected = r["chain_digest"]
        return {"state": "ok", "head": expected, "chained": len(chained),
                "pre_chain": len(pre), "first_bad_seq": None}

    def chain_status(self):
        """Verification state of the event hash chain, recomputed on every
        call: caching would let an out-of-band edit hide behind a stale OK."""
        with self.connect() as db:
            return self._verify_chain(db)

    def draft(self, project, topic, scope, conditions=None, evidence=None):
        project, topic = key(project, "project"), key(topic, "topic")
        scope = text(scope, "scope")
        if conditions is None:
            conditions = []
        if not isinstance(conditions, list) or len(conditions) > 12:
            raise LedgerError("conditions must be a list with at most 12 entries")
        conditions = [text(c, "condition", 1000) for c in conditions]
        if evidence is not None:
            # The adapter supplies the snapshot, never a model's asserted quote.
            if not isinstance(evidence, dict) or not all(k in evidence for k in ("session_id", "message_id", "messages", "digest")):
                raise LedgerError("invalid evidence snapshot")
            if digest(evidence["messages"]) != evidence["digest"]:
                raise LedgerError("evidence digest mismatch")
        payload = {"project": project, "topic": topic, "scope": scope,
                   "conditions": conditions, "evidence": evidence}
        checksum = digest(payload)
        with self.connect(write=True) as db:
            old = db.execute("SELECT id FROM proposals WHERE project=? AND topic=? AND digest=? ORDER BY rowid DESC LIMIT 1",
                             (project, topic, checksum)).fetchone()
            if old:
                existing = self._read(db, old["id"])
                if existing["status"] in {"proposed", "approved", "conditional"}:
                    return existing
                # A genuinely NEW proposal may re-request an unchanged revoked scope.
                # It receives a new id and requires a new explicit command; replay
                # of the old command still addresses only the terminal old receipt.
            pid = uuid.uuid4().hex[:12]
            db.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?)",
                       (pid, project, topic, canonical(payload), checksum, now()))
            return self._read(db, pid)

    def _read(self, db, pid):
        r = db.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()
        if not r:
            raise LedgerError("unknown decision id")
        payload = json.loads(r["payload"])
        if digest(payload) != r["digest"]:
            raise LedgerError("proposal integrity check failed")
        events = [dict(e) for e in db.execute("SELECT * FROM events WHERE proposal_id=? ORDER BY seq", (pid,))]
        for e in events:
            e["data"] = json.loads(e["data"])
        action = events[-1]["action"] if events else "proposed"
        status = {"approve": "conditional" if payload["conditions"] else "approved",
                  "satisfy": "approved", "reject": "rejected", "revoke": "revoked",
                  "supersede": "superseded", "proposed": "proposed"}[action]
        return {"id": pid, "token": f"{pid}:{r['digest'][:16]}",
                **payload, "status": status, "created_at": r["created_at"],
                "events": events, "record_basis": "local operator command" if events else "assistant draft",
                "approval_basis": "operator receipt; see current status" if any(e["action"] == "approve" for e in events) else "not established",
                "coverage": "registered decisions only; missing records do not establish absence of approval"}

    def get(self, pid):
        with self.connect() as db:
            item = self._read(db, pid)
            item["chain"] = self._verify_chain(db)
            return item

    def list(self, project=None, topic=None, offset=0, limit=50):
        if project is not None:
            project = key(project, "project")
        if topic is not None:
            topic = key(topic, "topic")
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 100:
            raise LedgerError("offset must be nonnegative; limit must be 1..100")
        with self.connect() as db:
            args, parts = [], []
            for col, value in (("project", project), ("topic", topic)):
                if value is not None:
                    parts.append(col + "=?")
                    args.append(value)
            where = " WHERE " + " AND ".join(parts) if parts else ""
            total = db.execute("SELECT COUNT(*) FROM proposals" + where, args).fetchone()[0]
            rows = db.execute("SELECT id FROM proposals" + where + " ORDER BY created_at,id LIMIT ? OFFSET ?",
                              args + [limit, offset]).fetchall()
            return {"decisions": [self._read(db, r[0]) for r in rows], "total": total,
                    "next_offset": offset + limit if offset + limit < total else None,
                    "chain": self._verify_chain(db),
                    "coverage": "registered decisions only; historical completeness unknown",
                    "scope_matching": "exact project/topic keys; semantic overlap across keys is not resolved"}

    def _token(self, db, token):
        if not isinstance(token, str) or token.count(":") != 1:
            raise LedgerError("use the exact id:digest token shown on the decision card")
        pid, _ = token.split(":")
        result = self._read(db, pid)
        if token != result["token"]:
            raise LedgerError("stale or incorrect decision token")
        return result

    def transition(self, token, action, *, session_id, command, replace=None, note=None):
        """Trusted operator surface only. Deliberately not registered as a model tool."""
        if action not in {"approve", "reject", "revoke", "satisfy"}:
            raise LedgerError("unsupported transition")
        session_id = text(session_id, "operator session", 300)
        command = text(command, "operator command", 8000)
        if action == "satisfy" and not note:
            raise LedgerError("satisfy requires the operator's evidence note for all listed conditions")
        if note is not None:
            note = text(note, "note", 2000)
        with self.connect(write=True) as db:
            return self._transition_in_tx(db, token, action, session_id=session_id,
                                          command=command, replace=replace, note=note)

    def _transition_in_tx(self, db, token, action, *, session_id, command, replace=None, note=None):
        item = self._token(db, token)
        state = item["status"]
        # An identical completed request is a no-op; replay never restores a revoked approval.
        last = item["events"][-1] if item["events"] else None
        if last and last["action"] == action and last["data"]["command"] == command:
            return item
        allowed = {"approve": {"proposed"}, "reject": {"proposed"},
                   "revoke": {"approved", "conditional"}, "satisfy": {"conditional"}}
        if state not in allowed[action]:
            raise LedgerError(f"cannot {action} a {state} decision; draft a new exact scope instead")
        if replace and action != "approve":
            raise LedgerError("replace is valid only with approve")
        if action == "approve":
            siblings = db.execute("SELECT id FROM proposals WHERE project=? AND topic=? AND id<>?",
                                  (item["project"], item["topic"], item["id"])).fetchall()
            live = [self._read(db, r[0]) for r in siblings]
            live = [r for r in live if r["status"] in {"approved", "conditional"}]
            if live and (not replace or len(live) != 1 or live[0]["token"] != replace):
                raise LedgerError("an approved decision exists for this topic; use approve NEW replace OLD explicitly")
            if replace and (not live or live[0]["token"] != replace):
                raise LedgerError("replacement must identify the current approved decision in the same topic")
        data = {"session_id": session_id, "command": command,
                "actor": "local_operator", "note": note, "replaces": replace}
        if replace:
            old = self._token(db, replace)
            self._append_event(db, old["id"], "supersede", {**data, "replaced_by": token})
        self._append_event(db, item["id"], action, data)
        return self._read(db, item["id"])


    # Confirmation challenges are persisted so a real Hermes CLI invocation can
    # preview in one process and commit in a later process. They are not security
    # tokens against same-UID Python/filesystem access (see README threat model).
    def prepare_review(self, token, action, *, session_id, command, preview, replace=None, note=None):
        if action not in {"approve", "reject", "revoke", "satisfy"}:
            raise LedgerError("unsupported review action")
        session_id = text(session_id, "operator session", 300)
        command = text(command, "operator command", 8000)
        if action == "satisfy" and not note:
            raise LedgerError("satisfy requires the operator's evidence note for all listed conditions")
        if note is not None:
            note = text(note, "note", 2000)
        if replace and action != "approve":
            raise LedgerError("replace is valid only with approve")
        token = text(token, "decision token", 100)
        with self.connect(write=True) as db:
            item = self._token(db, token)
            allowed = {"approve": {"proposed"}, "reject": {"proposed"},
                       "revoke": {"approved", "conditional"}, "satisfy": {"conditional"}}
            if item["status"] not in allowed[action]:
                raise LedgerError(f"cannot {action} a {item['status']} decision; draft a new exact scope instead")
            if action == "approve":
                siblings = db.execute("SELECT id FROM proposals WHERE project=? AND topic=? AND id<>?",
                                      (item["project"], item["topic"], item["id"])).fetchall()
                live = [self._read(db, row[0]) for row in siblings]
                live = [other for other in live if other["status"] in {"approved", "conditional"}]
                if live and (not replace or len(live) != 1 or live[0]["token"] != replace):
                    raise LedgerError("an approved decision exists for this topic; use approve NEW replace OLD explicitly")
                if replace and (len(live) != 1 or live[0]["token"] != replace):
                    raise LedgerError("replacement must identify the current approved decision in the same topic")
            revision = db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]
            nonce = secrets.token_urlsafe(24)
            epoch = int(time.time())
            # An operator session may have only one pending review. Old challenges
            # are deleted, not turned into ledger events.
            db.execute("DELETE FROM pending_reviews WHERE session_id=? OR expires_at<?", (session_id, epoch))
            db.execute("""INSERT INTO pending_reviews
                      (nonce, proposal_id, token, action, session_id, command,
                       replace_token, note, preview_digest, event_revision, expires_at)
                      VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                       (nonce, item["id"], token, action, session_id, command,
                        replace, note, digest(preview), revision, epoch + 900))
            return nonce

    def get_pending_review(self, nonce, session_id):
        nonce = text(nonce, "confirmation code", 120)
        with self.connect() as db:
            row = db.execute("SELECT * FROM pending_reviews WHERE nonce=?", (nonce,)).fetchone()
            if not row or row["session_id"] != session_id or row["expires_at"] < time.time():
                raise LedgerError("confirmation is missing, expired, or belongs to another operator session; preview again")
            return dict(row)

    def cancel_review(self, nonce, session_id):
        with self.connect(write=True) as db:
            deleted = db.execute("DELETE FROM pending_reviews WHERE nonce=? AND session_id=?", (nonce, session_id))
            return deleted.rowcount == 1

    def confirm_review(self, nonce, session_id, preview):
        """Validate and consume challenge + transition in ONE SQLite transaction."""
        session_id = text(session_id, "operator session", 300)
        with self.connect(write=True) as db:
            row = db.execute("SELECT * FROM pending_reviews WHERE nonce=?", (nonce,)).fetchone()
            if not row or row["session_id"] != session_id or row["expires_at"] < time.time():
                raise LedgerError("confirmation is missing, expired, or belongs to another operator session; preview again")
            if row["event_revision"] != db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]:
                raise LedgerError("ledger changed after preview; preview again before confirming")
            if row["preview_digest"] != digest(preview):
                raise LedgerError("decision preview or source verification changed; preview again before confirming")
            result = self._transition_in_tx(db, row["token"], row["action"],
                     session_id=session_id, command=row["command"] + " -> confirmed " + nonce,
                     replace=row["replace_token"], note=row["note"])
            db.execute("DELETE FROM pending_reviews WHERE nonce=?", (nonce,))
            return result
