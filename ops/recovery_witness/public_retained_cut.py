"""Immutable independent WAL cuts for bounded Windows witness replies.

Routine replies do not copy a database or re-read the growing live WAL history.
One background preparation retains a WAL-only snapshot for each new signed head.
The original base and retained cut stay protected by OS read/no-delete leases
through each reply. No artifact is automatically removed.
"""

from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import file_digest, sha256
import json
import hmac
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import sys
import time

from .public_continuity import require, unique
from .rotating_physical_wal import RotatingWal
from .wal_checkpoint import RecoverableCheckpoints, RestorePoint
from .wal_store import WalStore

MAX_CUTS = 128
MAX_WAL_BYTES = 2 * 1024**3
MAX_FILES = 32
MAX_FILE_BYTES = 512 * 1024**2
RESERVE_BYTES = 2 * 1024**3
PREPARE_SECONDS = 120
REPLY_SECONDS = 0.25


def pin(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_once(path, value):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


class ReadLeases:
    """Deny write/delete sharing, including writable mappings, on NTFS.

    Snapshot verification opens SQLite strictly read-only. Existing write handles
    or mappings prevent acquisition; new writes, mappings and deletion remain
    denied until every verification/reply using these bytes has finished.
    No handle is acquired on the live receiver's WAL or its catalog.
    """

    def __init__(self, paths):
        import ctypes
        from ctypes import wintypes
        import msvcrt

        require(sys.platform == "win32", "public_cut_windows_leases_required")
        require(
            0 < len(paths) <= MAX_FILES and len(set(paths)) == len(paths),
            "public_cut_handle_bound",
        )

        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.files = []
        self.closed = False
        try:
            for path in paths:
                path = Path(path)
                original = self.identity(path)
                require(0 < original[2] <= MAX_FILE_BYTES, "public_cut_file_size")
                # GENERIC_READ; FILE_SHARE_READ only. No WRITE or DELETE sharing.
                handle = self.kernel.CreateFileW(
                    str(path), 0x80000000, 1, None, 3, 0x80, None
                )
                require(
                    handle not in (None, wintypes.HANDLE(-1).value),
                    "public_cut_open_lease",
                )
                try:
                    fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                except BaseException:
                    self.kernel.CloseHandle(handle)
                    raise
                self.files.append((path, fd, original))
                require(
                    self.open_identity(fd) == original
                    and self.identity(path) == original,
                    "public_cut_file_replaced",
                )
        except BaseException:
            self.close()
            raise

    @staticmethod
    def open_identity(fd):
        item = os.fstat(fd)
        return item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns

    @staticmethod
    def identity(path):
        import stat

        item = path.lstat()
        require(
            path.resolve(strict=True) == path
            and stat.S_ISREG(item.st_mode)
            and item.st_nlink == 1
            and not getattr(item, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            "public_cut_file_path",
        )
        return item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns

    def check(self, deadline):
        require(not self.closed and bool(self.files), "public_cut_lease_closed")
        for path, fd, expected in self.files:
            require(time.monotonic() < deadline, "public_cut_reply_budget")
            require(
                self.open_identity(fd) == expected and self.identity(path) == expected,
                "public_cut_leased_file_changed",
            )

    def close(self):
        if self.closed:
            return
        self.closed = True
        failures = []
        for _, fd, _ in reversed(self.files):
            try:
                os.close(fd)
            except OSError as problem:
                failures.append(problem)
        self.files.clear()
        if failures:
            raise failures[0]


@contextmanager
def immutable_sqlite(path):
    """Read-only connection for bytes already held by a deny-write lease."""
    with closing(
        sqlite3.connect(
            path.as_uri() + "?mode=ro&immutable=1",
            uri=True,
            timeout=0.05,
            isolation_level=None,
        )
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        require(
            db.execute("PRAGMA journal_mode").fetchone() == ("delete",),
            "public_cut_snapshot_journal_mode",
        )
        db.execute("BEGIN")
        try:
            yield db
        finally:
            db.rollback()


class ImmutableWalStore(WalStore):
    @contextmanager
    def transaction(self, *, initialize=False):
        require(not initialize, "public_cut_snapshot_write_refused")
        original = self.file_id()
        with immutable_sqlite(self.path) as db:
            value = db.execute(
                "SELECT identity,key_proof FROM profile WHERE singleton=1"
            ).fetchone()
            require(
                value is not None and value[0] == self.profile and len(value[1]) == 28,
                "public_cut_snapshot_profile",
            )
            self.aead.decrypt(value[1][:12], value[1][12:], self.header)
            yield db
            require(self.file_id() == original, "public_cut_snapshot_replaced")


class ImmutableRotatingWal(RotatingWal):
    @contextmanager
    def catalog(self, initial=False):
        require(not initial, "public_cut_snapshot_write_refused")
        original = ReadLeases.identity(self.meta)
        with immutable_sqlite(self.meta) as db:
            row = db.execute(
                "SELECT profile,tag FROM installation WHERE id=1"
            ).fetchone()
            require(
                row is not None
                and row[0] == self.profile
                and hmac.compare_digest(row[1], self.tag(b"identity", self.profile)),
                "public_cut_snapshot_binding",
            )
            yield db
            require(
                ReadLeases.identity(self.meta) == original,
                "public_cut_snapshot_replaced",
            )

    def part(self, idx):
        return ImmutableWalStore(
            self.file(idx),
            replace(self.identity, first_lsn=self.first + idx * self.window),
            self.key,
        )

    def save(self, db, idx, end):
        raise ValueError("public_cut_snapshot_write_refused")

    def roll(self, db, idx):
        raise ValueError("public_cut_snapshot_write_refused")


class PreparedCut:
    def __init__(self, gate, leases, generation, raw, service_public_key, folder):
        self.gate = gate
        self.leases = leases
        self.generation = generation
        self.raw = raw
        self.service_public_key = service_public_key
        self.folder = folder

    def append(self, generation, raw, *, service_public_key=None):
        """Fresh bounded journal check; immutable bytes remain leased throughout."""
        deadline = time.monotonic() + REPLY_SECONDS
        require(
            generation == self.generation
            and type(generation) is int
            and raw == self.raw
            and service_public_key == self.service_public_key,
            "public_cut_request_binding",
        )
        self.leases.check(deadline)
        journal = self.gate.journal
        before = journal._file_id()
        head = journal.identity.checked_record(raw)
        with closing(
            sqlite3.connect(
                journal.path.as_uri() + "?mode=rw",
                uri=True,
                timeout=0.05,
                isolation_level=None,
            )
        ) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            require(
                db.execute("PRAGMA journal_mode").fetchone() == ("delete",),
                "public_cut_journal_mode",
            )
            db.execute("BEGIN")
            try:
                journal._check_service_key(service_public_key)
                require(
                    journal._state(db, generation) is None
                    and db.execute(
                        "SELECT public_key FROM publishers WHERE generation=?",
                        (generation,),
                    ).fetchone()
                    == (service_public_key,),
                    "public_cut_publisher_fenced",
                )
                require(
                    db.execute(
                        "SELECT seq,record FROM records ORDER BY seq DESC LIMIT 1"
                    ).fetchone()
                    == (head.sequence, raw)
                    and db.execute(
                        "SELECT seq,digest FROM tail WHERE singleton=1"
                    ).fetchone()
                    == (head.sequence, head.record_digest),
                    "public_cut_current_head_changed",
                )
                require(journal._file_id() == before, "public_cut_journal_replaced")
            finally:
                db.rollback()
        self.leases.check(deadline)
        require(
            journal._file_id() == before and time.monotonic() < deadline,
            "public_cut_reply_budget",
        )

    def close(self):
        self.leases.close()


class CutPreparer:
    """Retain one verified WAL cut per new record; reuse it after process restart."""

    def __init__(self, gate, base, directory):
        self.gate, self.base = gate, base
        self.directory = Path(directory)
        require(
            self.directory.parent.resolve(strict=True) == self.directory.parent,
            "public_cut_parent",
        )
        self.directory.mkdir(exist_ok=True)
        require(
            self.directory.resolve(strict=True) == self.directory,
            "public_cut_directory",
        )

    def __call__(self, generation, raw, *, service_public_key=None):
        deadline = time.monotonic() + PREPARE_SECONDS
        head = self.gate.journal.identity.checked_record(raw)
        require(
            type(generation) is int
            and type(service_public_key) is bytes
            and len(service_public_key) == 32,
            "public_cut_publisher_identity",
        )
        # Refuse an old/forked/fenced signed request before consuming disk.
        journal = self.gate.journal
        with journal._transaction() as db:
            require(
                journal._state(db, generation) is None
                and db.execute(
                    "SELECT public_key FROM publishers WHERE generation=?",
                    (generation,),
                ).fetchone()
                == (service_public_key,),
                "public_cut_publisher_fenced",
            )
            previous = db.execute(
                "SELECT seq,record FROM records ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            require(previous is not None, "public_cut_original_enrollment_required")
            saved = journal.identity.checked_record(previous[1])
            require(
                previous[0] == saved.sequence
                and db.execute(
                    "SELECT seq,digest FROM tail WHERE singleton=1"
                ).fetchone()
                == (saved.sequence, saved.record_digest)
                and (
                    (raw == previous[1] and head.sequence == saved.sequence)
                    or (
                        head.sequence == saved.sequence + 1
                        and head.previous_record == saved.record_digest
                    )
                ),
                "public_cut_request_not_next",
            )
        key = head.record_digest.hex()
        entries = list(self.directory.iterdir())
        require(
            len(entries) <= MAX_CUTS
            and all(
                p.is_dir()
                and p.resolve(strict=True) == p
                and not p.is_symlink()
                and re.fullmatch(r"cut-[0-9a-f]{64}-[0-9a-f]{16}", p.name)
                for p in entries
            ),
            "public_cut_retention_inventory",
        )
        with closing(self.gate.connect()) as db:
            known = self.gate.lookup(db, head)
        # A fully retained cut is reused after reconnect/restart; no routine ack
        # or process restart creates another whole-history copy.
        if known is not None:
            for folder in entries:
                if (
                    folder.name.startswith("cut-" + key + "-")
                    and (folder / "COMPLETE.json").is_file()
                ):
                    return self.open(
                        folder, generation, raw, service_public_key, known, deadline
                    )
        require(len(entries) < MAX_CUTS, "public_cut_retention_capacity")
        observed = self.gate.observe_source(raw) if known is None else None
        if observed is not None:
            require(
                type(observed) is RestorePoint
                and observed.sequence == head.sequence
                and observed.record_digest == head.record_digest.hex()
                and observed.event_digest == head.event_digest.hex()
                and observed.system_id == self.gate.wal.identity.system_id
                and observed.timeline == self.gate.wal.identity.timeline,
                "public_cut_source_binding",
            )
        cut_lsn = observed.lsn if observed is not None else known
        require(
            type(cut_lsn) is int and cut_lsn >= self.gate.wal.identity.first_lsn,
            "public_cut_source_position",
        )
        # This authenticated tail read is only a cheap catch-up precondition.
        # Full history authentication still occurs on the retained snapshot.
        until = min(deadline, time.monotonic() + 10)
        while self.live_end() < cut_lsn:
            require(time.monotonic() < until, "public_cut_not_yet_retained")
            time.sleep(0.05)
        files = [self.gate.wal.meta, *self.gate.wal.path.glob("wal-*.sqlite3")]
        require(
            0 < len(files) <= MAX_FILES - 3
            and sum(p.stat().st_size for p in files) <= MAX_WAL_BYTES,
            "public_cut_wal_capacity",
        )
        require(
            shutil.disk_usage(self.directory).free > MAX_WAL_BYTES + RESERVE_BYTES,
            "public_cut_disk_reserve",
        )
        folder = self.directory / ("cut-" + key + "-" + secrets.token_hex(8))
        folder.mkdir(exist_ok=False)
        try:
            snapshot, end = self.gate.wal.snapshot(folder / "wal")
            require(
                time.monotonic() < deadline and end >= cut_lsn,
                "public_cut_not_yet_retained",
            )
            names = sorted(p.name for p in snapshot.path.iterdir())
            require(
                names
                and set(names)
                == {
                    "parts.sqlite3",
                    *(p.name for p in snapshot.path.glob("wal-*.sqlite3")),
                },
                "public_cut_snapshot_inventory",
            )
            copied = sum((snapshot.path / n).stat().st_size for n in names)
            require(
                copied <= MAX_WAL_BYTES and len(names) <= MAX_FILES - 3,
                "public_cut_snapshot_capacity",
            )
            now = datetime.now(timezone.utc)
            manifest = dict(
                installation=self.gate.journal.identity.installation,
                generation=generation,
                recordSha256=key,
                servicePublicKey=service_public_key.hex(),
                baseSha256=self.base.ciphertext_sha256,
                baseManifestSha256=self.base.manifest_sha256,
                cutLsn=cut_lsn,
                snapshotEnd=end,
                walBytes=copied,
                walFiles={n: pin(snapshot.path / n) for n in names},
                capturedUtc=now.isoformat(),
                retainThroughUtc=(now + timedelta(days=30)).isoformat(),
                automaticPruning=False,
                wholeDatabaseCopied=False,
            )
            write_once(folder / "CUT.json", manifest)
            prepared = self.open(
                folder,
                generation,
                raw,
                service_public_key,
                cut_lsn,
                deadline,
                observed=observed,
            )
            try:
                write_once(
                    folder / "COMPLETE.json",
                    dict(
                        passed=True,
                        manifestSha256=pin(folder / "CUT.json"),
                        recordSha256=key,
                        retainedWALVerified=True,
                    ),
                )
            except BaseException:
                prepared.close()
                raise
            return prepared
        except BaseException as problem:
            write_once(
                folder / "FAILED.json",
                dict(
                    passed=False,
                    failureType=type(problem).__name__,
                    automaticallyRemoved=False,
                ),
            )
            raise

    def live_end(self):
        wal = self.gate.wal
        with wal.catalog() as db:
            index, watermark = wal.active(db)
            with wal.part(index).transaction() as part:
                end = wal.part(index).head(part)[0]
            require(
                watermark <= end <= wal.first + (index + 1) * wal.window,
                "public_cut_live_tail",
            )
            return end

    def open(
        self,
        folder,
        generation,
        raw,
        service_public_key,
        cut_lsn,
        deadline,
        observed=None,
    ):
        require(time.monotonic() < deadline, "public_cut_prepare_budget")
        manifest_path = folder / "CUT.json"
        require(
            folder.resolve(strict=True) == folder
            and manifest_path.resolve(strict=True) == manifest_path,
            "public_cut_manifest_path",
        )
        require(0 < manifest_path.stat().st_size < 16384, "public_cut_manifest_size")
        manifest = json.loads(manifest_path.read_bytes(), object_pairs_hook=unique)
        require(
            manifest["installation"] == self.gate.journal.identity.installation
            and manifest["generation"] == generation
            and manifest["recordSha256"] == sha256(raw).hexdigest()
            and manifest["servicePublicKey"] == service_public_key.hex()
            and manifest["baseSha256"] == self.base.ciphertext_sha256
            and manifest["baseManifestSha256"] == self.base.manifest_sha256
            and manifest["cutLsn"] == cut_lsn
            and type(cut_lsn) is int
            and manifest["automaticPruning"] is False,
            "public_cut_manifest_binding",
        )
        names = manifest["walFiles"]
        require(
            type(names) is dict
            and 0 < len(names) <= MAX_FILES - 3
            and all(
                n == "parts.sqlite3" or re.fullmatch(r"wal-[0-9]{5}\.sqlite3", n)
                for n in names
            ),
            "public_cut_manifest_paths",
        )
        directory = folder / "wal"
        require(
            directory.resolve(strict=True) == directory
            and {p.name for p in directory.iterdir()} == set(names),
            "public_cut_retained_inventory",
        )
        paths = [
            self.base.ciphertext,
            self.base.manifest,
            manifest_path,
            *(directory / n for n in names),
        ]
        leases = ReadLeases(paths)
        try:
            require(
                manifest_path.read_bytes()
                == json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
                + b"\n",
                "public_cut_canonical_manifest",
            )
            for name, expected in names.items():
                require(
                    type(expected) is str
                    and re.fullmatch(r"[0-9a-f]{64}", expected)
                    and pin(directory / name) == expected,
                    "public_cut_snapshot_pin",
                )
            snapshot = ImmutableRotatingWal(
                directory,
                self.gate.wal.identity,
                self.gate.wal.key,
                self.gate.wal.window,
            )
            original = self.gate
            frozen = RecoverableCheckpoints(
                original.path,
                original.journal,
                snapshot,
                bytes.fromhex(self.base.ciphertext_sha256),
                self.base.check,
                (
                    (lambda _: observed)
                    if observed is not None
                    else original.observe_source
                ),
            )
            frozen.append(generation, raw, service_public_key=service_public_key)
            require(time.monotonic() < deadline, "public_cut_prepare_budget")
            leases.check(time.monotonic() + REPLY_SECONDS)
            return PreparedCut(
                frozen, leases, generation, raw, service_public_key, folder
            )
        except BaseException:
            leases.close()
            raise
