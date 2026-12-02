"""Entry point copied as runner.py in the immutable public recovery package."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import subprocess
import sys
import time


def need(ok, category):
    if not ok:
        raise ValueError(category)


def admit(manifest, pin):
    """Verify every imported byte before adding the protected package to sys.path."""
    root = Path(__file__).resolve().parent
    need(
        manifest == root / "SERVICE.json" and manifest.resolve(strict=True) == manifest,
        "public_runner_manifest_location",
    )
    raw = manifest.read_bytes()
    need(
        len(raw) <= 65536
        and re.fullmatch(r"[0-9a-f]{64}", pin)
        and sha256(raw).hexdigest() == pin,
        "public_runner_manifest_pin",
    )

    def unique(items):
        value = dict(items)
        need(len(value) == len(items), "public_runner_duplicate_key")
        return value

    data = json.loads(raw, object_pairs_hook=unique)
    files = data["files"]
    need(
        type(files) is dict and "runner.py" in files and 10 <= len(files) <= 100,
        "public_runner_code_manifest",
    )
    for name, expected in files.items():
        relative = PurePosixPath(name)
        need(
            not relative.is_absolute()
            and ".." not in relative.parts
            and str(relative) == name
            and "\\" not in name
            and ":" not in name,
            "public_runner_code_path",
        )
        path = root / name
        state = path.lstat()
        need(
            path.resolve(strict=True) == path
            and path.is_file()
            and state.st_nlink == 1
            and re.fullmatch(r"[0-9a-f]{64}", expected),
            "public_runner_source_identity",
        )
        with path.open("rb") as stream:
            need(
                file_digest(stream, "sha256").hexdigest() == expected,
                "public_runner_source_changed",
            )
    actual = {
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    }
    need(actual == set(files) | {"SERVICE.json"}, "public_runner_unlisted_code")
    sys.path[:0] = [str(root), str(root / "backend")]
    return data


class ChildJob:
    """Closing this process-owned Windows job terminates only its descendants."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes

        need(sys.platform == "win32", "public_runner_windows_job")

        class Basic(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IO(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_ulonglong)
                for name in (
                    "ReadOperationCount",
                    "WriteOperationCount",
                    "OtherOperationCount",
                    "ReadTransferCount",
                    "WriteTransferCount",
                    "OtherTransferCount",
                )
            ]

        class Extended(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", Basic),
                ("IoInfo", IO),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        self.kernel.SetInformationJobObject.restype = wintypes.BOOL
        self.kernel.AssignProcessToJobObject.argtypes = [
            wintypes.HANDLE,
            wintypes.HANDLE,
        ]
        self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.native = ctypes.WinDLL("ntdll", use_last_error=True)
        self.native.NtResumeProcess.argtypes = [wintypes.HANDLE]
        self.native.NtResumeProcess.restype = wintypes.LONG
        self.handle = self.kernel.CreateJobObjectW(None, None)
        need(bool(self.handle), "public_runner_job_creation")
        config = Extended()
        config.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not self.kernel.SetInformationJobObject(
            self.handle, 9, ctypes.byref(config), ctypes.sizeof(config)
        ):
            self.close()
            raise ValueError("public_runner_job_limits")

    def assign(self, process):
        need(
            bool(self.kernel.AssignProcessToJobObject(self.handle, process._handle)),
            "public_runner_child_assignment",
        )

    def start(self, process):
        # Popen closes the primary thread handle. Resume the suspended process
        # only after job assignment, so no child can escape in the startup gap.
        self.assign(process)
        need(
            self.native.NtResumeProcess(process._handle) == 0,
            "public_runner_child_resume",
        )

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def save_health(area, report):
    """A prior interrupted write is retained, without blocking a new receipt."""
    pending = area / ("supervisor-" + secrets.token_hex(16) + ".pending.json")
    final = area / "supervisor.json"
    if final.exists() or final.is_symlink():
        need(
            final.resolve(strict=True) == final and final.stat().st_nlink == 1,
            "public_runner_health_identity",
        )
    with pending.open("x", encoding="utf8") as output:
        json.dump(report, output, sort_keys=True)
        output.flush()
        os.fsync(output.fileno())
    os.replace(pending, final)


def supervise(args, context):
    context.base()
    need(context.gate().path.is_file(), "public_runner_initial_cut_required")
    job = ChildJob()
    children = {}
    attempts = {"receive": 0, "witness": 0}
    next_receipt = 0
    try:
        while True:
            for action in ("receive", "witness"):
                child = children.get(action)
                if child is None or child.poll() is not None:
                    if child is not None:
                        child.wait()
                    # Each child revalidates its complete manifest and identity.
                    argv = [
                        sys.executable,
                        "-I",
                        "-B",
                        str(Path(__file__).resolve()),
                        "--manifest",
                        str(args.manifest),
                        "--manifest-sha256",
                        args.manifest_sha256,
                        "--action",
                        action,
                    ]
                    child = subprocess.Popen(
                        argv,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW
                        | 0x4,  # CREATE_SUSPENDED
                    )
                    children[action] = child
                    attempts[action] += 1
                    try:
                        job.start(child)
                    except BaseException:
                        child.kill()
                        child.wait(timeout=5)
                        raise
            if time.monotonic() >= next_receipt:
                # Process liveness is explicitly separate from durable source
                # flush or closure acceptance; no private failure text is saved.
                report = {
                    "observedUtc": datetime.now(timezone.utc).isoformat(),
                    "installation": context.identity.installation,
                    "manifestSha256": args.manifest_sha256,
                    "scope": "supervisor_process_liveness_only",
                    "attempts": attempts,
                    "childrenRunning": {
                        key: value.poll() is None for key, value in children.items()
                    },
                }
                save_health(context.area, report)
                next_receipt = time.monotonic() + 30
            time.sleep(4)
    finally:
        job.close()
        for child in children.values():
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument(
        "--action",
        required=True,
        choices=(
            "supervise",
            "capture",
            "receive",
            "witness",
            "inspect",
            "bootstrap-capture",
            "bootstrap-receive",
            "enroll-cuts",
        ),
    )
    args = parser.parse_args()
    data = admit(args.manifest, args.manifest_sha256)
    from ops.recovery_witness.public_station_service import Context

    context = Context(
        args.manifest,
        args.manifest_sha256,
        bootstrap=args.action.startswith("bootstrap-"),
    )
    if args.action in ("receive", "bootstrap-receive"):
        context.receive()
    elif args.action == "witness":
        context.serve()
    elif args.action == "supervise":
        supervise(args, context)
    elif args.action in ("capture", "bootstrap-capture"):
        from ops.recovery_witness.public_archive import capture

        result = capture(context, bootstrap=args.action == "bootstrap-capture")
        print(
            json.dumps(
                {
                    "passed": result["passed"],
                    "captureId": result["captureId"],
                    "restoreSeconds": result["restoreSeconds"],
                }
            )
        )
    elif args.action == "enroll-cuts":
        gate = context.gate()
        need(
            context.snapshot_head()["sequence"] == 0,
            "public_runner_existing_cut_history",
        )
        if not gate.path.exists():
            gate.enroll()
        gate.append(1, context.genesis, service_public_key=context.service)
        print(
            json.dumps(
                {"initialCutVerified": True, "installation": data["installation"]}
            )
        )
    else:
        context.base()
        print(
            json.dumps(
                {
                    "passed": True,
                    "installation": data["installation"],
                    "walEnd": context.wal.verified_end(),
                    "headSequence": context.snapshot_head()["sequence"],
                    "source": context.facts("status"),
                }
            )
        )


if __name__ == "__main__":
    main()
