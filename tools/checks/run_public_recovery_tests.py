"""Run public recovery models; no enrolled service, Docker, keys or host is used."""

import argparse
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
COMMON = (
    "ImmutableReplayTests",
    "PublicCaptureFailureTests",
    "PublicStatusTests",
    "RecoverableCheckpointTests",
    "RetainedCaptureTests",
)
WINDOWS = (
    "ImmutableLeaseTests",
    "RealJournalResponderTests",
    "WindowsSupervisorTests",
)


def dependency_subset():
    """Use precisely the existing crypto versions/hashes, without a new lock."""
    raw = (ROOT / "tools/checks/requirements-runtime.lock").read_text()
    blocks = re.findall(r"(?m)^([a-z][a-z0-9-]*==[^\n]+(?:\n[ \t]+[^\n]+)*)", raw)
    selected = [
        v
        for v in blocks
        if v.split("==", 1)[0] in {"cryptography", "cffi", "pycparser"}
    ]
    if len(selected) != 3 or any("--hash=sha256:" not in v for v in selected):
        raise ValueError("public_recovery_existing_dependency_lock")
    return "\n".join(selected) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dependency-lock", type=Path)
    args = parser.parse_args()
    if args.dependency_lock is not None:
        with args.dependency_lock.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(dependency_subset())
        return 0
    if sys.platform not in {"linux", "win32"}:
        raise ValueError("public_recovery_test_platform")
    sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
    names = COMMON + (WINDOWS if sys.platform == "win32" else ())
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ["ops.recovery_witness.test_public_continuity." + name for name in names]
    )
    expected = 26 if sys.platform == "win32" else 16
    if suite.countTestCases() != expected:
        raise ValueError("public_recovery_test_inventory")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    passed = (
        result.wasSuccessful() and not result.skipped and result.testsRun == expected
    )
    print(
        json.dumps(
            {
                "passed": passed,
                "tests": result.testsRun,
                "skipped": len(result.skipped),
                "platform": sys.platform,
                "installedService": False,
                "dockerUsed": False,
            }
        )
    )
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
