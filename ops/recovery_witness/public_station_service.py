"""Pinned Windows public recovery service; no enrollment or policy changes.

Source programs are materialized and reviewed with the installation manifest.
All source transport uses the existing authenticated SSH alias and stdin. This
service never falls back to another installation, key, image or backup.
"""

from contextlib import contextmanager, closing
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import sqlite3
import struct
import subprocess
import sys

from .channel import FRAME_BYTES, respond
from .forward_station import ACL
from .journal import Witness
from .public_continuity import RetainedBase, TimelyCheckpointResponder, require, unique
from .receive import read_profile
from .rotating_physical_wal import RotatingWal
from .station import load_station_key
from .wal_checkpoint import RecoverableCheckpoints, RestorePoint
from .wal_store import MAX_FRAME, WalIdentity

PRIVATE = "42af0362-0092-4d04-95d3-98aa2e1f6cc1"
SOURCE_NAMES = {
    "status",
    "bootstrap-status",
    "base",
    "bootstrap-base",
    "boundary",
    "enable-sync",
    "wal",
    "relay",
}


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def exact(path):
    import stat

    state = path.lstat()
    require(
        path.resolve(strict=True) == path
        and stat.S_ISREG(state.st_mode)
        and state.st_nlink == 1
        and not getattr(state, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "public_service_file_path",
    )
    return path


def checked(path, pin, limit=65536):
    require(re.fullmatch(r"[0-9a-f]{64}", pin), "public_service_file_pin")
    with exact(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    require(
        len(raw) <= limit and sha256(raw).hexdigest() == pin,
        "public_service_file_changed",
    )
    return json.loads(raw, object_pairs_hook=unique)


def dpapi(blob):
    require(
        sys.platform == "win32" and 0 < len(blob) <= 16384, "public_service_windows_key"
    )
    program = """$ErrorActionPreference='Stop';$s=[IO.MemoryStream]::new()
try{[Console]::OpenStandardInput().CopyTo($s);$raw=$s.ToArray()
$opened=[Security.Cryptography.ProtectedData]::Unprotect($raw,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
$out=[Console]::OpenStandardOutput();$out.Write($opened,0,$opened.Length);$out.Flush()
}finally{if($opened){[Array]::Clear($opened,0,$opened.Length)};$s.Dispose()}
"""
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", program],
        input=blob,
        capture_output=True,
        timeout=12,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    require(
        result.returncode == 0 and 0 < len(result.stdout) <= 8192,
        "public_service_key_unavailable",
    )
    return result.stdout


def read_full(stream, count):
    output = bytearray()
    while len(output) < count:
        part = stream.read(count - len(output))
        if not part:
            raise EOFError("public_service_transport_closed")
        output.extend(part)
    return bytes(output)


class Context:
    def __init__(self, manifest, pin, *, bootstrap=False):
        require(sys.platform == "win32", "public_service_windows_station")
        self.root = manifest.parent.resolve(strict=True)
        self.data = checked(manifest, pin)
        data = self.data
        require(
            set(data)
            == {
                "schemaVersion",
                "installation",
                "stationCommitSha256",
                "preparedSha256",
                "activationSha256",
                "sourceScope",
                "files",
                "recipients",
                "base",
            }
            and type(data["schemaVersion"]) is int
            and data["schemaVersion"] == 1,
            "public_service_manifest_fields",
        )
        from retirement.fingerprints import canonical_uuid

        installation = canonical_uuid(data["installation"])
        require(installation != PRIVATE, "public_service_separate_installation")
        prefix = "public-recovery-bootstrap-v1-" if bootstrap else "public-recovery-v1-"
        expected = (
            Path(os.environ["LOCALAPPDATA"])
            / "Aqua/RecoveryTools"
            / (prefix + installation)
        )
        require(
            self.root == expected and manifest.name == "SERVICE.json",
            "public_service_protected_runtime",
        )
        files = data["files"]
        require(
            type(files) is dict and 10 <= len(files) <= 100,
            "public_service_code_manifest",
        )
        for name, expected in files.items():
            relative = PurePosixPath(name)
            require(
                not relative.is_absolute()
                and ".." not in relative.parts
                and str(relative) == name
                and "\\" not in name
                and ":" not in name,
                "public_service_code_path",
            )
            require(
                re.fullmatch(r"[0-9a-f]{64}", expected)
                and digest(exact(self.root / name)) == expected,
                "public_service_code_changed",
            )
        actual = {
            path.relative_to(self.root).as_posix()
            for path in self.root.rglob("*")
            if path.is_file()
        }
        require(
            actual == set(files) | {"SERVICE.json"},
            "public_service_unlisted_runtime_file",
        )
        require(
            {"source/" + name + ".py" for name in SOURCE_NAMES} <= set(files),
            "public_service_source_programs",
        )
        self.vault = Path(os.environ["LOCALAPPDATA"]) / "Aqua/Recovery"
        self.keys = self.vault.parent / "RecoveryIdentities"
        require(
            self.vault.resolve(strict=True) == self.vault
            and self.keys.resolve(strict=True) == self.keys,
            "public_service_existing_custody",
        )
        acl = subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", ACL],
            env={**os.environ, "AQUA_FORWARD_IDENTITY_DIRECTORY": str(self.keys)},
            capture_output=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        require(acl.returncode == 0, "public_service_key_acl")
        self.area = self.vault / "archives" / ("public-first-authority-" + installation)
        require(
            self.area.resolve(strict=True) == self.area,
            "public_service_existing_enrollment",
        )
        commit = checked(self.area / "station-commit.json", data["stationCommitSha256"])
        binding = checked(
            self.area / "public-source-binding.json",
            commit["publicSourceBindingSha256"],
        )
        activation = checked(
            self.area / "forward-activate.json", data["activationSha256"]
        )
        prepared = checked(self.area / "physical-source.json", data["preparedSha256"])
        self.profile = self.vault / "witness" / installation / "profile.json"
        self.identity = read_profile(exact(self.profile), commit["profileSha256"])
        self.genesis = exact(self.area / "signed-genesis.bin").read_bytes()
        head = self.identity.checked_record(self.genesis)
        require(
            commit["installation_id"]
            == binding["installation"]
            == self.identity.installation
            == installation
            and commit["generation"] == 1
            and commit["sequence"] == head.sequence == 0
            and commit["genesisSha256"]
            == binding["genesis"]
            == sha256(self.genesis).hexdigest(),
            "public_service_genesis_binding",
        )
        self.service = bytes.fromhex(commit["servicePublicKey"])
        witness_public = bytes.fromhex(commit["witnessPublicKey"])
        require(
            len({self.service, witness_public, self.identity.public_key}) == 3
            and len(self.service) == len(witness_public) == 32,
            "public_service_distinct_keys",
        )
        self.signer = load_station_key(self.identity, witness_public)
        self.scope = data["sourceScope"]
        require(
            set(self.scope)
            == {
                "installation",
                "genesisSha256",
                "verificationSha256",
                "publisherSha256",
                "witnessPublic",
                "stationCommitSha256",
                "runtime",
                "sourceSha256",
                "planSha256",
            },
            "public_service_source_scope",
        )
        public = dict(
            schemaVersion=1,
            installation_id=installation,
            identity_key_id=self.identity.key_id,
            key_commitment=self.identity.commitment.hex(),
            public_key=self.identity.public_key.hex(),
            runtime_image=binding["policy"]["runtimeImage"],
            source_sha256=binding["policy"]["sourceSha256"],
        )
        # Same canonical bytes used by stock operator_files.json_bytes.
        verification = json.dumps(
            public, sort_keys=True, separators=(",", ":")
        ).encode()
        require(
            self.scope["installation"] == installation
            and self.scope["genesisSha256"] == commit["genesisSha256"]
            and self.scope["witnessPublic"] == commit["witnessPublicKey"]
            and self.scope["stationCommitSha256"] == data["stationCommitSha256"]
            and self.scope["runtime"] == public["runtime_image"]
            and self.scope["sourceSha256"] == public["source_sha256"]
            and self.scope["verificationSha256"] == sha256(verification).hexdigest()
            and self.scope["publisherSha256"] == activation["publisher_profile_sha256"]
            and activation["installation_id"] == installation
            and activation["genesis_sha256"] == commit["genesisSha256"],
            "public_service_source_binding",
        )
        self.wal_identity = WalIdentity(**prepared["identity"])
        self.wal_identity.bytes()
        require(
            prepared["prepared"] is True
            and prepared["walCapMiB"] == 256
            and prepared["slot"] == "aqua_station_wal_v1"
            and prepared["role"] == "aqua_station_wal"
            and self.wal_identity.installation == installation
            and self.wal_identity.system_id == binding["policy"]["systemId"]
            and self.wal_identity.timeline == binding["policy"]["timeline"] == 1,
            "public_service_wal_binding",
        )
        key = dpapi(
            exact(self.keys / ("public-wal-" + installation + ".dpapi")).read_bytes()
        )
        require(len(key) == 32, "public_service_wal_key")
        self.wal = RotatingWal(
            self.area / "recoverable-wal", self.wal_identity, key, 128 * 1024**2
        )
        self.wal.verified_end()
        self.witness = Witness(
            self.profile.with_name("checkpoint.sqlite3"), self.identity
        )

    def base(self):
        data = self.data["base"]
        require(
            type(data) is dict
            and set(data) == {"directory", "baseSha256", "manifestSha256"},
            "public_service_base_required",
        )
        require(
            re.fullmatch(
                r"public-physical-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{16}", data["directory"]
            ),
            "public_service_base_directory",
        )
        path = self.vault / "archives" / data["directory"]
        base = RetainedBase(
            path / "cluster.age",
            path / "BASE.json",
            data["baseSha256"],
            data["manifestSha256"],
        )
        base.check()
        manifest = checked(base.manifest, data["manifestSha256"])
        require(
            manifest["passed"] is True
            and manifest["installation"] == self.identity.installation
            and manifest["restoredAppTables"] == 41
            and manifest["restoredAuthorityTables"] == 6
            and manifest["independentHeadMatched"] is True
            and manifest["cleanupVerified"] is True
            and manifest["baseSha256"] == data["baseSha256"]
            and manifest["identity"] == self.wal_identity.__dict__,
            "public_service_unqualified_physical_base",
        )
        return base

    @contextmanager
    def remote(self, action, request=None):
        require(action in SOURCE_NAMES, "public_service_source_action")
        file = self.root / "source" / (action + ".py")
        raw = exact(file).read_bytes()
        require(
            0 < len(raw) <= 160000
            and sha256(raw).hexdigest()
            == self.data["files"]["source/" + action + ".py"],
            "public_service_program_changed",
        )
        loader = "import hashlib,os,sys;n=int(sys.argv[1]);a=bytearray();\nwhile len(a)<n:\n b=os.read(0,n-len(a));assert b;a.extend(b)\nassert hashlib.sha256(a).hexdigest()==sys.argv[2];exec(compile(bytes(a),'aqua-public-recovery','exec'),{'__name__':'__main__'})"
        ssh = Path(os.environ["WINDIR"]) / "System32/OpenSSH/ssh.exe"
        argv = [
            str(ssh),
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "UpdateHostKeys=no",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "ForwardAgent=no",
            "-o",
            "ConnectTimeout=6",
            "-o",
            "ServerAliveInterval=8",
            "-o",
            "ServerAliveCountMax=2",
            "aqua-codex",
            shlex.join(
                [
                    "python3",
                    "-I",
                    "-B",
                    "-c",
                    loader,
                    str(len(raw)),
                    sha256(raw).hexdigest(),
                ]
            ),
        ]
        with subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as child:
            try:
                child.stdin.write(raw)
                if request is not None:
                    child.stdin.write(
                        (json.dumps(request, separators=(",", ":")) + "\n").encode()
                    )
                child.stdin.flush()
                yield child
            finally:
                if child.stdin is not None and not child.stdin.closed:
                    child.stdin.close()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)

    def facts(self, action, request=None):
        require(
            action in {"status", "bootstrap-status", "boundary"},
            "public_service_read_only_facts",
        )
        with self.remote(action, request) as child:
            child.stdin.close()
            child.stdin = None
            raw, _ = child.communicate(timeout=20)
            require(
                child.returncode == 0 and 0 < len(raw) < 4096,
                "public_service_source_observation",
            )
            return json.loads(raw, object_pairs_hook=unique)

    def receive(self):
        request = dict(
            identity=self.wal_identity.__dict__,
            offset=self.wal.verified_end(),
            witnessPublic=self.scope["witnessPublic"],
        )
        with self.remote("wal", request) as child:
            while True:
                flag = child.stdout.read(1)
                if not flag:
                    raise EOFError("public_service_wal_disconnected")
                require(flag == b"W", "public_service_wal_frame")
                offset, length = struct.unpack("!QI", read_full(child.stdout, 12))
                require(
                    length <= MAX_FRAME
                    and shutil.disk_usage(self.area).free >= 512 * 1024**2 + length,
                    "public_service_wal_capacity",
                )
                challenge = read_full(child.stdout, 32)
                raw = read_full(child.stdout, length)
                answer = self.wal.accept(self.signer, offset, raw, challenge)
                child.stdin.write(answer)
                child.stdin.flush()

    def gate(self):
        base = self.base()
        return RecoverableCheckpoints(
            self.area / "checkpoint-cuts.sqlite3",
            self.witness,
            self.wal,
            bytes.fromhex(base.ciphertext_sha256),
            base.check,
            lambda raw: RestorePoint(**self.facts("boundary", {"record": raw.hex()})),
        )

    def serve(self):
        from .public_retained_cut import CutPreparer

        gate = self.gate()
        require(gate.path.is_file(), "public_service_enrolled_cuts_required")
        adapter = TimelyCheckpointResponder(
            gate, CutPreparer(gate, self.base(), self.area / "retained-checkpoint-cuts")
        )
        try:
            with self.remote("relay") as child:
                require(
                    read_full(child.stdout, 1) == b"R",
                    "public_service_relay_unavailable",
                )
                while True:
                    flag = child.stdout.read(1)
                    if not flag:
                        raise EOFError("public_service_relay_disconnected")
                    require(flag == b"Q", "public_service_relay_frame")
                    raw = read_full(child.stdout, FRAME_BYTES)
                    try:
                        answer = b"A" + respond(
                            adapter, 1, self.service, self.signer, raw
                        )
                    except Exception:
                        answer = b"D" + bytes(64)
                    child.stdin.write(answer)
                    child.stdin.flush()
        finally:
            adapter.stop()

    def snapshot_head(self, folder=None):
        with self.witness._transaction() as db:
            require(
                self.witness._state(db, 1) is None, "public_service_generation_fenced"
            )
            head = self.witness._scan(db, 1, "")
            if folder is not None:
                output = folder / "witness.sqlite3"
                with output.open("xb"):
                    pass
                with (
                    closing(
                        sqlite3.connect(
                            self.witness.path.as_uri() + "?mode=ro", uri=True
                        )
                    ) as reader,
                    closing(sqlite3.connect(output)) as writer,
                ):
                    reader.backup(writer)
                    require(
                        writer.execute("PRAGMA integrity_check").fetchall()
                        == [("ok",)],
                        "public_service_journal_integrity",
                    )
                with output.open("rb+") as handle:
                    os.fsync(handle.fileno())
                replica = Witness(output, self.identity)
                with replica._transaction() as other:
                    require(
                        replica._scan(other, 1, "") == head,
                        "public_service_journal_snapshot",
                    )
            return dict(
                sequence=head.sequence,
                head_hex=head.head.hex(),
                chainSha256=head.chain_sha256,
            )
