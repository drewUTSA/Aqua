from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import subprocess
import sys
import time

from . import public_continuity as public
from .test_wal_checkpoint import RecoverableCheckpointTests


def healthy():
    return dict(
        source_lsn="1/1000005",
        policy=public.POLICY,
        commit_policy="on",
        slot_cap="256MB",
        readers=1,
        station=public.SLOT + "|" + public.ROLE + "|sync|1/1000005",
        slot_healthy=True,
        no_unsafe_role_override=True,
    )


class PublicStatusTests(unittest.TestCase):
    def test_exact_synchronous_reader_and_reject_each_policy_escape(self):
        self.assertEqual(
            public.source_status(lambda *_: json.dumps(healthy()).encode()), healthy()
        )
        bad = [
            ("readers", 0),
            ("readers", 2),
            ("readers", True),
            ("slot_cap", "-1"),
            ("slot_healthy", False),
            ("slot_healthy", 1),
            ("policy", ""),
            ("commit_policy", "local"),
            ("no_unsafe_role_override", False),
            ("station", public.SLOT + "|other|sync|1/1000005"),
            ("station", public.SLOT + "|" + public.ROLE + "|async|1/1000005"),
            ("source_lsn", "1/1; DROP"),
            ("source_lsn", "100000000/0"),
        ]
        for key, value in bad:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                public.source_status(
                    lambda *_: json.dumps({**healthy(), key: value}).encode()
                )
        with self.assertRaises(ValueError):
            public.source_status(
                lambda *_: json.dumps({**healthy(), "extra": 1}).encode()
            )
        with self.assertRaises(ValueError):
            public.source_status(lambda *_: b'{"source_lsn":"1/0","source_lsn":"1/0"}')

    def test_bootstrap_only_accepts_single_authenticated_async_reader(self):
        row = {
            **healthy(),
            "policy": "",
            "station": public.SLOT + "|" + public.ROLE + "|async|1/5",
        }
        self.assertEqual(
            public.source_status(
                lambda *_: json.dumps(row).encode(), require_synchronous=False
            ),
            row,
        )
        with self.assertRaises(ValueError):
            public.source_status(lambda *_: json.dumps(row).encode())


@unittest.skipUnless(sys.platform == "win32", "Windows immutable retained-cut leases")
class RealJournalResponderTests(unittest.TestCase):
    setUp = RecoverableCheckpointTests.setUp
    signed = RecoverableCheckpointTests.signed
    observe = RecoverableCheckpointTests.observe

    def responder(self):
        from .public_retained_cut import CutPreparer
        from .rotating_physical_wal import RotatingWal
        from .wal_checkpoint import RecoverableCheckpoints

        if not hasattr(self, "retained_base"):
            root = self.store.path.parent
            wal = root / "live-wal"
            wal.mkdir()
            self.store = RotatingWal(wal, self.store.identity, os.urandom(32), 1 << 24)
            self.store.initialize()
            cipher, manifest = root / "base.age", root / "BASE.json"
            cipher.write_bytes(b"original synthetic encrypted base")
            manifest.write_bytes(b'{"syntheticIndependentlyRestored":true}')
            self.retained_base = public.RetainedBase(
                cipher,
                manifest,
                sha256(cipher.read_bytes()).hexdigest(),
                sha256(manifest.read_bytes()).hexdigest(),
            )
            self.gate = RecoverableCheckpoints(
                root / "public-cuts.sqlite3",
                self.journal,
                self.store,
                bytes.fromhex(self.retained_base.ciphertext_sha256),
                self.retained_base.check,
                self.observe,
            )
            self.gate.enroll()
            self.cut_directory = root / "retained-cuts"
        value = public.TimelyCheckpointResponder(
            self.gate, CutPreparer(self.gate, self.retained_base, self.cut_directory)
        )
        self.addCleanup(value.stop)
        return value

    def pending(self, responder, raw):
        with self.assertRaisesRegex(ValueError, "pending"):
            responder.append(1, raw, service_public_key=self.publisher)
        responder.worker.join(2)
        self.assertFalse(responder.worker.is_alive())

    def test_real_signed_journal_and_encrypted_wal_must_both_be_durable(self):
        responder = self.responder()
        self.pending(responder, self.genesis)
        responder.append(1, self.genesis, service_public_key=self.publisher)
        second = self.signed(1, sha256(self.genesis).digest())
        self.end += 5
        with self.assertRaisesRegex(ValueError, "pending"):
            responder.append(1, second, service_public_key=self.publisher)
        time.sleep(0.1)
        self.assertTrue(responder.worker.is_alive())
        with closing(self.gate.connect()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM cuts").fetchone(), (1,))
        self.store.append(self.end - 5, b"fresh")
        responder.worker.join(2)
        self.assertFalse(responder.worker.is_alive())
        responder.append(1, second, service_public_key=self.publisher)
        # The acknowledged cut is an independent retained copy: losing the live
        # receiver's file does not erase that proof or make a stale cache safe.
        self.store.file(0).unlink()
        responder.append(1, second, service_public_key=self.publisher)
        retained = responder.prepared.folder / "wal" / "wal-00000.sqlite3"
        with self.assertRaises(PermissionError):
            retained.unlink()
        with self.assertRaises(OSError):
            with retained.open("r+b") as stream:
                stream.write(b"corruption")
                stream.flush()
        responder.stop()
        retained.unlink()
        replacement = self.responder()
        self.pending(replacement, second)
        self.assertIsNone(replacement.prepared)

    def test_slow_source_has_one_worker_and_shutdown_prevents_further_ack(self):
        entered, finish = threading.Event(), threading.Event()
        observe = self.observe

        def slow(raw):
            entered.set()
            if not finish.wait(2):
                raise TimeoutError("test deadline")
            return observe(raw)

        responder = self.responder()
        self.gate.observe_source = slow
        with self.assertRaisesRegex(ValueError, "pending"):
            responder.append(1, self.genesis, service_public_key=self.publisher)
        self.assertTrue(entered.wait(1))
        first = responder.worker
        for _ in range(5):
            with self.assertRaisesRegex(ValueError, "pending"):
                responder.append(1, self.genesis, service_public_key=self.publisher)
            self.assertIs(first, responder.worker)
        finish.set()
        responder.stop()
        with self.assertRaisesRegex(ValueError, "stopped"):
            responder.append(1, self.genesis, service_public_key=self.publisher)

    def test_repeated_fast_replies_keep_immutable_cut_and_recheck_generation(self):
        responder = self.responder()
        self.pending(responder, self.genesis)
        self.assertIsNotNone(responder.prepared, responder.last_failure)
        prepared = responder.prepared
        artifact_count = len(list(self.cut_directory.iterdir()))

        def no_history_scan():
            self.fail("full WAL replay must not run in the reply path")

        prepared.gate.wal.verified_end = no_history_scan
        for _ in range(20):
            started = time.monotonic()
            responder.append(1, self.genesis, service_public_key=self.publisher)
            self.assertLess(time.monotonic() - started, 0.25)
        self.assertEqual(len(list(self.cut_directory.iterdir())), artifact_count)
        from uuid import uuid4

        self.journal.fence(1, str(uuid4()))
        with self.assertRaisesRegex(ValueError, "fenced"):
            responder.append(1, self.genesis, service_public_key=self.publisher)

    def test_restart_reuses_retained_artifact_and_never_requeries_source(self):
        responder = self.responder()
        self.pending(responder, self.genesis)
        responder.append(1, self.genesis, service_public_key=self.publisher)
        folders = list(self.cut_directory.iterdir())
        responder.stop()

        def source_unavailable(_):
            self.fail("an existing cut must be fully verified from its retained bytes")

        self.gate.observe_source = source_unavailable
        replacement = self.responder()
        self.pending(replacement, self.genesis)
        replacement.append(1, self.genesis, service_public_key=self.publisher)
        self.assertEqual(list(self.cut_directory.iterdir()), folders)

    def test_capacity_refuses_new_cut_before_copy_or_source_query(self):
        from .public_retained_cut import MAX_CUTS

        responder = self.responder()
        for number in range(MAX_CUTS):
            (self.cut_directory / ("cut-" + "a" * 64 + f"-{number:016x}")).mkdir()
        before = self.calls
        self.pending(responder, self.genesis)
        self.assertEqual(self.calls, before)
        self.assertIsNone(responder.prepared)
        self.assertEqual(len(list(self.cut_directory.iterdir())), MAX_CUTS)

    def test_actual_signed_channel_uses_fresh_nonces_with_bounded_reply(self):
        import struct

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from retirement.publisher import RECEIPT, REQUEST
        from .channel import respond
        from .journal import Witness

        service = Ed25519PrivateKey.generate()
        signer = Ed25519PrivateKey.generate()
        self.publisher = service.public_key().public_bytes_raw()
        self.journal = Witness(
            self.store.path.parent / "channel.sqlite3", self.identity
        )
        self.journal.enroll(self.genesis, service_public_key=self.publisher)
        responder = self.responder()
        self.pending(responder, self.genesis)
        replies = set()
        for _ in range(20):
            body = struct.pack("!Q", 1) + os.urandom(32) + self.genesis
            request = body + service.sign(REQUEST + body)
            started = time.monotonic()
            answer = respond(responder, 1, self.publisher, signer, request)
            self.assertLess(time.monotonic() - started, 0.25)
            signer.public_key().verify(answer, RECEIPT + sha256(request).digest())
            replies.add(answer)
        self.assertEqual(len(replies), 20)
        with self.assertRaises(Exception):
            respond(
                responder,
                1,
                self.publisher,
                signer,
                request[:-1] + bytes([request[-1] ^ 1]),
            )

    def test_signed_boundary_requires_source_head_and_both_original_rows(self):
        record = self.signed(1, sha256(self.genesis).digest())
        physical = dict(
            installation=self.identity.installation,
            system_id="137192837465",
            timeline=1,
        )
        event = "|".join(
            [self.identity.installation] * 3 + ["2", "a" * 64, "staging"]
        ).encode()
        calls = []

        def query(sql, database):
            calls.append((sql, database))
            if sql == public.STATUS_SQL:
                return json.dumps(healthy()).encode()
            if "read_events" in sql:
                return event
            return b"1"

        result = public.restore_point(
            self.identity, record, lambda: record, query, physical
        )
        self.assertEqual(result["record_digest"], sha256(record).hexdigest())
        self.assertTrue(any("octet_length(manifest)=369" in sql for sql, _ in calls))
        for failed in ("retirement.control", "app.deletion_jobs"):
            with self.subTest(failed=failed), self.assertRaises(ValueError):
                public.restore_point(
                    self.identity,
                    record,
                    lambda: record,
                    lambda sql, db: b"0" if failed in sql else query(sql, db),
                    physical,
                )
        with self.assertRaisesRegex(ValueError, "head_changed"):
            public.restore_point(
                self.identity, record, lambda: self.genesis, query, physical
            )
        self.assertTrue(all(sql.startswith("SELECT") for sql, _ in calls))


@unittest.skipUnless(sys.platform == "win32", "Windows deny-write handles")
class ImmutableLeaseTests(unittest.TestCase):
    def test_write_mapping_before_or_during_lease_is_refused(self):
        import mmap
        from .public_retained_cut import ReadLeases

        with TemporaryDirectory() as name:
            path = Path(name).resolve() / "retained.bin"
            path.write_bytes(b"original retained bytes")
            # Keep only the writable mapping: even after its original Python
            # file handle closes, deny-share-write acquisition must fail.
            with path.open("r+b") as source:
                mapped = mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_WRITE)
            try:
                with self.assertRaisesRegex(ValueError, "open_lease"):
                    ReadLeases([path])
            finally:
                mapped.close()
            lease = ReadLeases([path])
            try:
                with self.assertRaises(OSError):
                    path.open("r+b")
                with self.assertRaises(OSError):
                    mmap.mmap(lease.files[0][1], 0, access=mmap.ACCESS_WRITE)
                with self.assertRaises(OSError):
                    path.unlink()
                self.assertEqual(path.read_bytes(), b"original retained bytes")
                lease.check(time.monotonic() + 0.25)
            finally:
                lease.close()
            with path.open("r+b") as source:
                with mmap.mmap(
                    source.fileno(), 0, access=mmap.ACCESS_WRITE
                ) as writable:
                    writable[:4] = b"next"
                    writable.flush()
            self.assertTrue(path.read_bytes().startswith(b"next"))

    def test_handle_bound_refuses_before_opening_any_file(self):
        from .public_retained_cut import MAX_FILES, ReadLeases

        with self.assertRaisesRegex(ValueError, "handle_bound"):
            ReadLeases([Path(str(number)) for number in range(MAX_FILES + 1)])


class RetainedCaptureTests(unittest.TestCase):
    def test_pinned_original_base_refuses_replacement_or_missing_bytes(self):
        with TemporaryDirectory() as name:
            root = Path(name).resolve()
            archive, manifest = root / "cluster.age", root / "BASE.json"
            archive.write_bytes(b"age-encryption.org/v1\nfixture ciphertext")
            manifest.write_bytes(b'{"restored":true}')
            base = public.RetainedBase(
                archive,
                manifest,
                sha256(archive.read_bytes()).hexdigest(),
                sha256(manifest.read_bytes()).hexdigest(),
            )
            base.check()
            manifest.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "changed"):
                base.check()
            archive.unlink()
            with self.assertRaises(FileNotFoundError):
                base.check()

    def test_schedule_requires_actual_pair_restore_and_30_day_retention(self):
        now = datetime.now(timezone.utc)
        receipt = dict(
            passed=True,
            installation="test",
            restoredAppTables=41,
            restoredAuthorityTables=6,
            restoredMigrations=10,
            independentHeadMatched=True,
            nativeManifestVerified=True,
            bothOriginalRecipientsRequired=True,
            cleanupVerified=True,
            writersResumed=False,
            automaticPruning=False,
            capturedUtc=now.isoformat(),
            retainThroughUtc=(now + timedelta(days=30)).isoformat(),
            restoreSeconds=12.0,
            baseSha256="a" * 64,
            signedHeadSha256="b" * 64,
            journalSha256="c" * 64,
        )
        public.completed_capture(receipt, installation="test", now=now)
        for key, value in (
            ("passed", False),
            ("restoredAuthorityTables", 0),
            ("restoredMigrations", 0),
            ("nativeManifestVerified", False),
            ("bothOriginalRecipientsRequired", False),
            ("cleanupVerified", False),
            ("writersResumed", True),
            ("automaticPruning", True),
            ("installation", "another"),
            ("restoreSeconds", True),
            ("restoreSeconds", 14401),
            ("retainThroughUtc", (now + timedelta(days=29)).isoformat()),
            ("capturedUtc", (now - timedelta(days=2)).isoformat()),
            ("baseSha256", "short"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                public.completed_capture(
                    {**receipt, key: value}, installation="test", now=now
                )

    def test_interrupted_health_receipt_does_not_block_next_atomic_record(self):
        from .public_runner import save_health

        with TemporaryDirectory() as name:
            root = Path(name).resolve()
            old = root / "supervisor.pending.json"
            old.write_bytes(b"interrupted prior process")
            save_health(root, {"childrenRunning": {"receive": True}})
            self.assertEqual(old.read_bytes(), b"interrupted prior process")
            self.assertEqual(
                json.loads((root / "supervisor.json").read_bytes()),
                {"childrenRunning": {"receive": True}},
            )


class ImmutableReplayTests(unittest.TestCase):
    setUp = RecoverableCheckpointTests.setUp
    signed = RecoverableCheckpointTests.signed
    observe = RecoverableCheckpointTests.observe

    def test_read_only_replay_preserves_authenticated_snapshot_and_refuses_writes(self):
        from .public_retained_cut import ImmutableRotatingWal
        from .rotating_physical_wal import RotatingWal

        folder = self.store.path.parent / "rotating"
        folder.mkdir()
        key = os.urandom(32)
        live = RotatingWal(folder, self.store.identity, key, 1 << 24)
        live.initialize()
        live.append(live.first, b"original synthetic WAL")
        copied, end = live.snapshot(self.store.path.parent / "copy")
        readonly = ImmutableRotatingWal(copied.path, live.identity, key, live.window)
        before = {
            p.name: sha256(p.read_bytes()).hexdigest() for p in copied.path.iterdir()
        }
        self.assertEqual(readonly.verified_end(), end)
        self.assertEqual(
            {p.name: sha256(p.read_bytes()).hexdigest() for p in copied.path.iterdir()},
            before,
        )
        with readonly.catalog() as connection:
            with self.assertRaises(Exception):
                connection.execute("DELETE FROM progress")
        with self.assertRaisesRegex(ValueError, "write_refused"):
            readonly.save(None, 0, end)
        with self.assertRaisesRegex(ValueError, "write_refused"):
            readonly.roll(None, 0)
        # Authentication is still executed in read-only mode, not replaced by
        # an SQLite quick-check or a remembered file timestamp.
        import sqlite3

        with closing(sqlite3.connect(copied.file(0))) as db, db:
            db.execute("UPDATE chunks SET cipher=zeroblob(length(cipher))")
        with self.assertRaises(ValueError):
            readonly.verified_end()


class PublicCaptureFailureTests(unittest.TestCase):
    def test_restore_waits_past_standby_reads_until_exact_target_and_promotion(self):
        from .public_archive import LocalRestore

        restore = LocalRestore(None)
        identity = SimpleNamespace(system_id="1234", timeline=1)
        states = [
            dict(
                systemId="1234",
                timeline=1,
                previousTimeline=1,
                recovering=True,
                replayLsn="0/100",
            ),
            dict(
                systemId="1234",
                timeline=1,
                previousTimeline=1,
                recovering=True,
                replayLsn="0/200",
            ),
            dict(
                systemId="1234",
                timeline=2,
                previousTimeline=1,
                recovering=False,
                replayLsn="0/200",
            ),
        ]
        with (
            patch.object(
                restore, "sql", side_effect=[json.dumps(v).encode() for v in states]
            ) as sql,
            patch("ops.recovery_witness.public_archive.time.sleep"),
        ):
            result = restore.wait_replay("owned", 512, identity)
        self.assertEqual(sql.call_count, 3)
        self.assertFalse(result["recovering"])
        self.assertEqual(result["replayLsn"], "0/200")

    def test_restore_rejects_wrong_identity_timeline_and_truncated_replay(self):
        from .public_archive import LocalRestore

        identity = SimpleNamespace(system_id="1234", timeline=1)
        valid = dict(
            systemId="1234",
            timeline=2,
            previousTimeline=1,
            recovering=False,
            replayLsn="0/200",
        )
        for delta, error in (
            (dict(systemId="other"), "replay_identity"),
            (dict(timeline=3), "replay_timeline"),
            (dict(previousTimeline=2), "replay_timeline"),
            (dict(replayLsn="0/100"), "ended_before_target"),
        ):
            with self.subTest(delta=delta):
                restore = LocalRestore(None)
                with (
                    patch.object(
                        restore, "sql", return_value=json.dumps(valid | delta).encode()
                    ),
                    self.assertRaisesRegex(ValueError, error),
                ):
                    restore.wait_replay("owned", 512, identity)

    def test_restore_standby_wait_has_a_fixed_deadline(self):
        from .public_archive import LocalRestore

        restore = LocalRestore(None)
        with (
            patch(
                "ops.recovery_witness.public_archive.time.monotonic",
                side_effect=[0, 41],
            ),
            patch.object(restore, "sql") as sql,
            self.assertRaisesRegex(ValueError, "replay_not_complete"),
        ):
            restore.wait_replay(
                "owned", 512, SimpleNamespace(system_id="1234", timeline=1)
            )
        sql.assert_not_called()

    def test_ambiguous_create_is_recovered_by_exact_owned_name(self):
        from .public_archive import LocalRestore, PG

        restore = LocalRestore(None)
        cid = "1" * 64
        exists = False
        removed = []

        def command(*args, **kwargs):
            nonlocal exists
            if args[0] == "create":
                exists = True
                raise subprocess.TimeoutExpired("bounded-docker-create", 1)
            if args[0] == "ps":
                return cid.encode() if exists else b""
            if args[0] == "inspect":
                return (
                    f"{cid} {PG} {restore.run_id} escrow /{restore.run_id}-escrow"
                ).encode()
            if args[0] == "rm":
                self.assertEqual(args, ("rm", "-f", cid))
                removed.append(cid)
                exists = False
                return b""
            self.fail("unexpected local operation")

        restore.command = command
        with self.assertRaises(subprocess.TimeoutExpired):
            restore.create("escrow")
        self.assertEqual(restore.owned, [])
        restore.close()
        self.assertEqual(removed, [cid])

    def test_ambiguous_create_never_removes_a_changed_container(self):
        from .public_archive import LocalRestore

        restore = LocalRestore(None)
        restore.intended.add("escrow")
        calls = []

        def command(*args, **kwargs):
            calls.append(args)
            if args[0] == "ps":
                return ("1" * 64).encode()
            return b"unrelated-image-and-owner"

        restore.command = command
        with self.assertRaisesRegex(ValueError, "cleanup_identity"):
            restore.close()
        self.assertFalse(any(args[0] == "rm" for args in calls))

    def test_cleanup_failure_still_leaves_terminal_failed_receipt(self):
        from . import public_archive

        class BrokenCleanup:
            def __init__(self, context):
                pass

            def close(self):
                raise RuntimeError("cleanup fixture failed")

        def source_failed(*args):
            raise ValueError("source fixture failed")

        with TemporaryDirectory() as name:
            vault = Path(name).resolve()
            (vault / "archives").mkdir()
            context = SimpleNamespace(
                base=lambda: None,
                vault=vault,
                identity=SimpleNamespace(installation="synthetic-installation"),
                wal_identity=SimpleNamespace(system_id="1234"),
                snapshot_head=source_failed,
            )
            with (
                patch.object(public_archive, "LocalRestore", BrokenCleanup),
                patch.object(
                    public_archive.shutil,
                    "disk_usage",
                    return_value=SimpleNamespace(free=10 * 1024**3),
                ),
                self.assertRaisesRegex(ValueError, "source fixture failed"),
            ):
                public_archive.capture(context)
            receipts = list((vault / "archives").glob("*/FAILED.json"))
            self.assertEqual(len(receipts), 1)
            record = json.loads(receipts[0].read_bytes())
            self.assertFalse(record["passed"])
            self.assertFalse(record["cleanupVerified"])
            self.assertEqual(record["failureType"], "ValueError")
            self.assertEqual(record["cleanupFailureType"], "RuntimeError")
            self.assertNotIn("source fixture failed", receipts[0].read_text())


@unittest.skipUnless(sys.platform == "win32", "Windows process custody")
class WindowsSupervisorTests(unittest.TestCase):
    def test_child_is_suspended_until_owned_and_job_close_stops_descendant(self):
        from .public_runner import ChildJob
        import ctypes
        from ctypes import wintypes

        with TemporaryDirectory() as name:
            ready = Path(name) / "ready.json"
            script = (
                "import json,subprocess,sys,time;from pathlib import Path;"
                "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],"
                "creationflags=subprocess.CREATE_NO_WINDOW);"
                "Path(sys.argv[1]).write_text(json.dumps({'pid':p.pid}));time.sleep(60)"
            )
            job = ChildJob()
            child = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", script, str(ready)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW | 0x4,
            )
            descendant = None
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
            ]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            try:
                time.sleep(0.05)
                self.assertFalse(ready.exists())
                job.start(child)
                until = time.monotonic() + 4
                while not ready.exists() and time.monotonic() < until:
                    time.sleep(0.05)
                self.assertTrue(ready.exists())
                descendant = kernel.OpenProcess(
                    0x100000, False, json.loads(ready.read_text())["pid"]
                )
                self.assertTrue(descendant)
                job.close()
                # Windows job termination may report zero; bounded termination
                # of both 60-second processes is the relevant lifecycle proof.
                child.wait(timeout=4)
                self.assertEqual(kernel.WaitForSingleObject(descendant, 4000), 0)
            finally:
                job.close()
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=4)
                if descendant:
                    kernel.CloseHandle(descendant)
