"""Public recovery admission and bounded checkpoint service.

Deployment adapters supply the already enrolled source, independent encrypted WAL
store and original witness. This module never creates an identity, changes SQL
settings, opens a network listener, or resumes application writers.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import file_digest
import json
import re
import threading
from uuid import UUID

POLICY = "FIRST 1 (aqua_station_wal_v1)"
ROLE = "aqua_station_wal"
SLOT = "aqua_station_wal_v1"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "public_recovery_duplicate_key")
        result[key] = value
    return result


def lsn(value):
    require(
        type(value) is str and re.fullmatch(r"[0-9A-F]{1,8}/[0-9A-F]{1,8}", value),
        "public_recovery_lsn",
    )
    high, low = value.split("/")
    return (int(high, 16) << 32) + int(low, 16)


STATUS_SQL = """SELECT row_to_json(q) FROM (
SELECT pg_current_wal_flush_lsn()::text AS source_lsn,
current_setting('synchronous_standby_names') AS policy,
current_setting('synchronous_commit') AS commit_policy,
current_setting('max_slot_wal_keep_size') AS slot_cap,
NOT EXISTS(SELECT FROM pg_db_role_setting d,unnest(d.setconfig) AS c(setting)
 WHERE (setting LIKE 'synchronous_commit=%' AND setting<>'synchronous_commit=on')
 OR setting LIKE 'synchronous_standby_names=%') AS no_unsafe_role_override,
(SELECT count(*) FROM pg_stat_replication WHERE usename='aqua_station_wal') AS readers,
(SELECT application_name||'|'||usename||'|'||sync_state||'|'||coalesce(flush_lsn::text,'')
 FROM pg_stat_replication WHERE usename='aqua_station_wal'
 AND application_name='aqua_station_wal_v1') AS station,
(SELECT s.slot_type='physical' AND NOT s.temporary AND s.invalidation_reason IS NULL
 AND s.restart_lsn IS NOT NULL AND s.active AND s.active_pid=r.pid
 FROM pg_replication_slots s JOIN pg_stat_replication r ON r.pid=s.active_pid
 WHERE s.slot_name='aqua_station_wal_v1' AND r.usename='aqua_station_wal'
 AND r.application_name=s.slot_name) AS slot_healthy
) q"""


def source_status(query, *, require_synchronous=True):
    """The query adapter must execute a bounded READ ONLY transaction."""
    raw = query(STATUS_SQL, "aqua_app")
    require(type(raw) is bytes and 0 < len(raw) <= 2048, "public_recovery_status_size")
    value = json.loads(raw, object_pairs_hook=unique)
    require(
        type(value) is dict
        and set(value)
        == {
            "source_lsn",
            "policy",
            "commit_policy",
            "slot_cap",
            "readers",
            "station",
            "slot_healthy",
            "no_unsafe_role_override",
        },
        "public_recovery_status_fields",
    )
    lsn(value["source_lsn"])
    require(
        type(value["readers"]) is int
        and value["readers"] == 1
        and value["slot_healthy"] is True
        and value["slot_cap"] == "256MB",
        "public_recovery_reader_unavailable",
    )
    fields = (value["station"] or "").split("|")
    require(
        len(fields) == 4 and fields[:2] == [SLOT, ROLE],
        "public_recovery_reader_identity",
    )
    lsn(fields[3])
    if require_synchronous:
        require(
            value["policy"] == POLICY
            and value["commit_policy"] == "on"
            and value["no_unsafe_role_override"] is True
            and fields[2] == "sync",
            "public_recovery_synchronous_confirmation_required",
        )
    else:
        require(
            value["policy"] in ("", POLICY) and fields[2] in ("async", "sync"),
            "public_recovery_bootstrap_policy",
        )
    return value


def restore_point(identity, raw, last_record, query, physical_identity):
    """Bind a signed current header to original manifests and flushed source WAL.

    Only digests, aggregate predicates and public identity fields are returned.
    The source adapter independently binds the physical cluster and chain inode.
    """
    record = identity.checked_record(raw)
    require(raw == last_record(), "public_recovery_source_head_changed")
    installation = identity.installation
    require(
        str(UUID(installation)) == installation
        and str(UUID(identity.key_id)) == identity.key_id
        and physical_identity["installation"] == installation,
        "public_recovery_source_identity",
    )
    where = (
        f"installation_id='{installation}' AND identity_key_id='{identity.key_id}'"
        f" AND encode(key_commitment,'hex')='{identity.commitment.hex()}'"
        f" AND next_sequence-1={record.sequence}"
        f" AND encode(head_digest,'hex')='{record.event_digest.hex()}'"
    )
    require(
        query(
            "SELECT count(*) FROM retirement.control WHERE " + where, "aqua_retirement"
        )
        == b"1",
        "public_recovery_authority_head_mismatch",
    )
    if record.sequence:
        raw_event = query(
            "SELECT intent_id,owner_id,job_id,fingerprint_count,"
            "encode(fingerprint_root,'hex'),state FROM retirement.read_events("
            f"{record.sequence - 1},1) WHERE sequence={record.sequence}"
            f" AND encode(event_digest,'hex')='{record.event_digest.hex()}'",
            "aqua_retirement",
        )
        require(
            type(raw_event) is bytes and len(raw_event) < 512,
            "public_recovery_event_size",
        )
        event = raw_event.decode("ascii").split("|")
        require(
            len(event) == 6
            and all(str(UUID(value)) == value for value in event[:3])
            and event[3].isdigit()
            and 0 <= int(event[3]) <= 100000
            and re.fullmatch(r"[0-9a-f]{64}", event[4])
            and event[5] in ("staging", "sealed"),
            "public_recovery_original_event_missing",
        )
        statement = (
            f"SELECT count(*) FROM app.deletion_jobs WHERE intent_id='{event[0]}'"
            f" AND user_id='{event[1]}' AND id='{event[2]}'"
            f" AND installation_id='{installation}'"
            f" AND ((state='complete' AND '{event[5]}'='sealed')"
            f" OR (octet_length(manifest)={141 + 114 * int(event[3])}"
            " AND substring(manifest from 1 for 8)=decode('415155414d463100','hex')"
            f" AND substring(manifest from 110 for 32)=decode('{event[4]}','hex')))"
        )
        require(
            query(statement, "aqua_app") == b"1",
            "public_recovery_original_manifest_missing",
        )
    status = source_status(query)
    return {
        "system_id": physical_identity["system_id"],
        "timeline": physical_identity["timeline"],
        "sequence": record.sequence,
        "event_digest": record.event_digest.hex(),
        "record_digest": record.record_digest.hex(),
        "lsn": lsn(status["source_lsn"]),
    }


@dataclass(frozen=True)
class RetainedBase:
    """Pin an independently restored encrypted base without pruning old copies."""

    ciphertext: object
    manifest: object
    ciphertext_sha256: str
    manifest_sha256: str

    def check(self):
        import stat

        for path, expected in (
            (self.ciphertext, self.ciphertext_sha256),
            (self.manifest, self.manifest_sha256),
        ):
            require(
                type(expected) is str and re.fullmatch(r"[0-9a-f]{64}", expected),
                "public_recovery_base_pin",
            )
            original = path.lstat()
            require(
                path.resolve(strict=True) == path
                and stat.S_ISREG(original.st_mode)
                and original.st_nlink == 1
                and not getattr(original, "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "public_recovery_base_path",
            )
            with path.open("rb") as stream:
                require(
                    file_digest(stream, "sha256").hexdigest() == expected,
                    "public_recovery_base_changed",
                )
            after = path.lstat()
            require(
                (
                    original.st_dev,
                    original.st_ino,
                    original.st_size,
                    original.st_mtime_ns,
                )
                == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                "public_recovery_base_replaced",
            )


class TimelyCheckpointResponder:
    """One bounded pending confirmation; never acknowledge before the WAL gate.

    A source observation may wait for a round trip. The publisher receives a
    refusal while that observation is pending and safely retries its same frame.
    """

    def __init__(self, gate, prepare):
        self.gate = gate
        self.prepare = prepare
        self.prepared = None
        self.prepared_key = None
        self.worker = None
        self.lock = threading.Lock()
        self.stopped = False
        self.last_failure = None

    def append(self, generation, raw, *, service_public_key=None):
        self.gate.journal.identity.checked_record(raw)
        key = (generation, raw, service_public_key)
        with self.lock:
            require(not self.stopped, "public_recovery_responder_stopped")
            if self.prepared is not None and self.prepared_key == key:
                self.prepared.append(
                    generation, raw, service_public_key=service_public_key
                )
                return
            if self.worker is None or not self.worker.is_alive():

                def work():
                    prepared = None
                    try:
                        prepared = self.prepare(
                            generation, raw, service_public_key=service_public_key
                        )
                        with self.lock:
                            if self.stopped:
                                prepared.close()
                            else:
                                if self.prepared is not None:
                                    self.prepared.close()
                                self.prepared, self.prepared_key = prepared, key
                            prepared = None
                    except Exception as problem:
                        # No private frame, SQL, exception text or credential is retained.
                        self.last_failure = type(problem).__name__
                    finally:
                        if prepared is not None:
                            prepared.close()

                self.worker = threading.Thread(target=work, daemon=True)
                self.worker.start()
            raise ValueError("public_recovery_checkpoint_pending")

    def stop(self, timeout=20):
        with self.lock:
            self.stopped = True
            worker = self.worker
        if worker is not None:
            worker.join(timeout)
            require(not worker.is_alive(), "public_recovery_worker_still_running")
        with self.lock:
            if self.prepared is not None:
                self.prepared.close()
                self.prepared = None


def completed_capture(receipt, *, installation, now=None):
    """Only a fully restored, same-installation capture may advance a schedule."""
    now = now or datetime.now(timezone.utc)
    require(now.tzinfo is not None, "public_recovery_clock")
    require(
        receipt.get("passed") is True
        and receipt.get("installation") == installation
        and receipt.get("restoredAppTables") == 41
        and receipt.get("restoredAuthorityTables") == 6
        and receipt.get("restoredMigrations") == 10
        and receipt.get("independentHeadMatched") is True
        and receipt.get("nativeManifestVerified") is True
        and receipt.get("bothOriginalRecipientsRequired") is True
        and receipt.get("cleanupVerified") is True
        and receipt.get("writersResumed") is False
        and receipt.get("automaticPruning") is False,
        "public_recovery_capture_incomplete",
    )
    captured = datetime.fromisoformat(receipt["capturedUtc"])
    retained = datetime.fromisoformat(receipt["retainThroughUtc"])
    require(
        captured.tzinfo is not None
        and retained.tzinfo is not None
        and 0 <= (now - captured).total_seconds() <= 86400
        and (retained - captured).total_seconds() >= 30 * 86400
        and type(receipt.get("restoreSeconds")) in (int, float)
        and 0 < receipt["restoreSeconds"] <= 4 * 3600,
        "public_recovery_capture_age_or_retention",
    )
    # The physical cluster is encrypted successively for both original recipients;
    # it is one ciphertext, not two separately captured logical databases.
    for key in ("baseSha256", "journalSha256", "signedHeadSha256"):
        require(
            re.fullmatch(r"[0-9a-f]{64}", receipt.get(key, "")),
            "public_recovery_capture_pin",
        )
    return receipt
