"""Double-encrypted public cluster capture and isolated native restore.

The source stays online; only new, labelled, networkless local containers are
created. Both original recovery recipients are required to open the cluster.
No pruning, key generation, source write or source restart is implemented here.
"""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import time

from .public_continuity import lsn, require
from .public_station_service import digest, dpapi, exact

PG = "sha256:3645570cccdfa447589da9f57dd740faa29b30938e861289a5574b6ca6b03826"
DOCKER = ["docker", "--host=npipe:////./pipe/dockerDesktopLinuxEngine", "--tls=false"]


def inventory_sql(schema):
    require(schema in ("app", "retirement"), "public_capture_inventory_schema")
    return (
        "BEGIN READ ONLY; SET LOCAL statement_timeout='12s';\n"
        "SELECT format($query$ SELECT %L,count(*),encode(sha256(convert_to(coalesce(string_agg(d,'' ORDER BY d),''),'UTF8')),'hex') "
        "FROM (SELECT encode(sha256(convert_to(to_jsonb(r)::text,'UTF8')),'hex') AS d FROM %I.%I AS r) AS h $query$,"
        "tablename,schemaname,tablename) FROM pg_tables WHERE schemaname='"
        + schema
        + "' ORDER BY tablename\n\\gexec\nROLLBACK;\n"
    ).encode()


def commitment(raw):
    rows = raw.strip().splitlines()
    require(
        rows
        and all(
            re.fullmatch(rb"[a-z0-9_]+\|[0-9]+\|[0-9a-f]{64}", row) for row in rows
        ),
        "public_capture_inventory",
    )
    from hashlib import sha256

    return dict(
        tables=len(rows),
        rows=sum(int(row.split(b"|")[1]) for row in rows),
        sha256=sha256(b"\n".join(rows)).hexdigest(),
    )


def save(path, data):
    with path.open("x", encoding="utf8", newline="\n") as output:
        json.dump(data, output, sort_keys=True, indent=2)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())


class LocalRestore:
    def __init__(self, context):
        self.context = context
        self.run_id = "aqua-public-restore-" + secrets.token_hex(12)
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("DOCKER_", "BUILDX_"))
        }
        self.deadline = time.monotonic() + 450
        self.owned = []
        self.intended = set()

    def command(self, *args, data=None, timeout=30):
        remaining = self.deadline - time.monotonic()
        require(remaining > 0, "public_capture_deadline")
        process = subprocess.run(
            [*DOCKER, *args],
            input=data,
            capture_output=True,
            env=self.env,
            timeout=min(timeout, remaining),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        require(
            process.returncode == 0
            and len(process.stdout) < 4 * 1024**2
            and len(process.stderr) < 65536,
            "public_capture_local_operation",
        )
        return process.stdout.strip()

    def create(self, role, database=False):
        require(role in ("escrow", "database"), "public_capture_container_role")
        require(role not in self.intended, "public_capture_role_already_used")
        require(
            not self.command(
                "ps",
                "-aq",
                "--no-trunc",
                "--filter",
                "name=^/" + self.run_id + "-" + role + "$",
            ),
            "public_capture_name_already_present",
        )
        # Keep the exact attempted name before asking the daemon to create it.
        # A lost CLI response must not make an owned container undiscoverable.
        self.intended.add(role)
        args = [
            "create",
            "--pull=never",
            "--name",
            self.run_id + "-" + role,
            "--label",
            "aqua.public.restore=" + self.run_id,
            "--label",
            "aqua.public.role=" + role,
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--user=999:999",
            "--cpus=1",
            "--memory=768m",
            "--memory-swap=768m",
            "--pids-limit=96",
            "--log-driver=none",
            "--tmpfs=/tmp:rw,nosuid,nodev,"
            + ("noexec" if database else "exec")
            + ",size=64m,mode=1777",
        ]
        if database:
            args += [
                "--tmpfs=/var/lib/postgresql/data:rw,nosuid,nodev,size=512m,uid=999,gid=999,mode=0700",
                "--tmpfs=/var/run/postgresql:rw,nosuid,nodev,size=8m,uid=999,gid=999,mode=0775",
            ]
        args += ["--entrypoint=/bin/sleep", PG, "480"]
        cid = self.command(*args).decode()
        require(re.fullmatch(r"[0-9a-f]{64}", cid), "public_capture_container_id")
        self.owned.append((cid, role))
        self.check(cid, role)
        self.command("start", cid)
        return cid

    def check(self, cid, role):
        observed = (
            self.command(
                "inspect",
                "--format",
                '{{.Id}} {{.Image}} {{index .Config.Labels "aqua.public.restore"}} {{index .Config.Labels "aqua.public.role"}} {{.Name}}',
                cid,
            )
            .decode()
            .split()
        )
        require(
            observed == [cid, PG, self.run_id, role, "/" + self.run_id + "-" + role],
            "public_capture_owned_identity",
        )

    def copy(self, cid, files):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w") as archive:
            for name, (raw, mode) in files.items():
                require(
                    re.fullmatch(r"[a-z-]+", name) and len(raw) <= 32 * 1024**2,
                    "public_capture_memory_file",
                )
                item = tarfile.TarInfo(name)
                item.size = len(raw)
                item.mode = mode
                archive.addfile(item, io.BytesIO(raw))
        self.command(
            "exec",
            "-i",
            cid,
            "tar",
            "-xf",
            "-",
            "--no-same-owner",
            "-C",
            "/tmp",
            data=payload.getvalue(),
        )

    def unlock(self):
        escrow = self.create("escrow")
        for name in ("age", "age-keygen"):
            path = self.context.root / "tools" / name
            require(
                digest(exact(path)) == self.context.data["files"]["tools/" + name],
                "public_capture_encryption_tool",
            )
            self.copy(escrow, {name: (path.read_bytes(), 0o500)})
        path = self.context.keys / "forward-v1.dpapi"
        encrypted = exact(path).read_bytes()
        require(0 < len(encrypted) < 8192, "public_capture_existing_keys_required")
        private = json.loads(dpapi(encrypted))
        require(set(private) == {"app", "authority"}, "public_capture_two_recipients")
        self.copy(
            escrow, {name: (private[name].encode("ascii"), 0o400) for name in private}
        )
        del private
        recipients = {
            name: self.command(
                "exec", escrow, "/tmp/age-keygen", "-y", "/tmp/" + name
            ).decode()
            for name in ("app", "authority")
        }
        require(
            recipients == self.context.data["recipients"]
            and len(set(recipients.values())) == 2
            and all(
                re.fullmatch(r"age1[a-z0-9]{58}", value)
                for value in recipients.values()
            ),
            "public_capture_original_recipients",
        )
        return escrow, recipients

    def pipeline(self, commands, source, output, timeout=170):
        jobs = []
        deadline = min(self.deadline, time.monotonic() + timeout)
        current = source
        try:
            for index, args in enumerate(commands):
                child = subprocess.Popen(
                    args,
                    stdin=current,
                    stdout=output if index == len(commands) - 1 else subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=self.env,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                jobs.append(child)
                if current is not source:
                    current.close()
                current = child.stdout
            for child in reversed(jobs):
                require(
                    child.wait(timeout=max(0.1, deadline - time.monotonic())) == 0,
                    "public_capture_encrypted_pipeline",
                )
        finally:
            for child in reversed(jobs):
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)

    def sql(self, pg, statement, database="aqua_app", *, timeout=30):
        require(
            database in ("postgres", "aqua_app", "aqua_retirement"),
            "public_capture_offline_database",
        )
        return self.command(
            "exec",
            "-i",
            pg,
            "psql",
            "-XqAtw",
            "-v",
            "ON_ERROR_STOP=1",
            "-h",
            "/var/run/postgresql",
            "-U",
            "postgres",
            "-d",
            database,
            data=statement.encode() if isinstance(statement, str) else statement,
            timeout=timeout,
        )

    def wait_replay(self, pg, end, identity):
        """Do not mistake accepting standby reads for a completed native restore."""
        require(type(end) is int and end > 0, "public_capture_replay_target")
        until = min(self.deadline, time.monotonic() + 40)
        query = (
            "SET statement_timeout='2s'; SELECT json_build_object("
            "'systemId',s.system_identifier::text,'timeline',c.timeline_id,"
            "'previousTimeline',c.prev_timeline_id,'recovering',pg_is_in_recovery(),"
            "'replayLsn',pg_last_wal_replay_lsn()::text) "
            "FROM pg_control_system() s,pg_control_checkpoint() c"
        )
        while True:
            remaining = until - time.monotonic()
            require(remaining > 0, "public_capture_replay_not_complete")
            state = json.loads(
                self.sql(pg, query, "postgres", timeout=min(5, remaining))
            )
            require(
                state["systemId"] == identity.system_id,
                "public_capture_replay_identity",
            )
            require(type(state["recovering"]) is bool, "public_capture_replay_state")
            if not state["recovering"]:
                require(
                    state["timeline"] == identity.timeline + 1
                    and state["previousTimeline"] == identity.timeline,
                    "public_capture_replay_timeline",
                )
                require(
                    state["replayLsn"] is not None and lsn(state["replayLsn"]) >= end,
                    "public_capture_replay_ended_before_target",
                )
                return state
            time.sleep(min(0.1, max(0, until - time.monotonic())))

    def replay(self, pg, store):
        label = self.command("exec", pg, "cat", "/var/lib/postgresql/data/backup_label")
        match = re.search(
            rb"(?m)^START WAL LOCATION: ([A-F0-9]{1,8})/([A-F0-9]{1,8}) \(file ([A-F0-9]{24})\)$",
            label,
        )
        require(match and len(label) < 4096, "public_capture_backup_label")
        size = store.identity.segment_bytes
        start = (int(match[1], 16) << 32) + int(match[2], 16)
        floor = start - start % size
        require(floor >= store.identity.first_lsn, "public_capture_base_coverage")
        segment = floor // size
        per = 2**32 // size
        require(
            match[3]
            == f"{store.identity.timeline:08X}{segment//per:08X}{segment%per:08X}".encode(),
            "public_capture_base_timeline",
        )
        part, position = bytearray(), floor

        def flush(final=False):
            nonlocal segment, part
            if final:
                part.extend(bytes(size - len(part)))
            require(len(part) == size, "public_capture_segment_size")
            name = f"{store.identity.timeline:08X}{segment//per:08X}{segment%per:08X}"
            self.command(
                "exec",
                "-i",
                pg,
                "sh",
                "-ec",
                'umask 077; cat > "$1"',
                "aqua-offline-wal",
                "/var/lib/postgresql/data/pg_wal/" + name,
                data=part,
            )
            part = bytearray()
            segment += 1

        def sink(pos, raw):
            nonlocal position
            if pos + len(raw) <= floor:
                return
            skip = max(0, floor - pos)
            pos += skip
            raw = raw[skip:]
            require(pos == position, "public_capture_wal_gap")
            position += len(raw)
            while raw:
                count = min(size - len(part), len(raw))
                part.extend(raw[:count])
                raw = raw[count:]
                if len(part) == size:
                    flush()

        end = store.replay(sink)
        require(end == position and end >= start, "public_capture_wal_endpoint")
        if part:
            flush(True)
        return end

    def close(self):
        # Resource cleanup has its own bounded budget even after a failed capture.
        self.deadline = time.monotonic() + 60
        failures = []
        for role in sorted(self.intended):
            try:
                raw = self.command(
                    "ps",
                    "-aq",
                    "--no-trunc",
                    "--filter",
                    "name=^/" + self.run_id + "-" + role + "$",
                ).decode()
                if not raw:
                    continue
                require(
                    re.fullmatch(r"[0-9a-f]{64}", raw),
                    "public_capture_ambiguous_owned_name",
                )
                self.check(raw, role)
                require(
                    not any(
                        cid != raw
                        for cid, saved_role in self.owned
                        if saved_role == role
                    ),
                    "public_capture_owned_container_replaced",
                )
                self.command("rm", "-f", raw)
            except BaseException as problem:
                failures.append(problem)
        if failures:
            raise ValueError(
                "public_capture_cleanup_identity_or_removal"
            ) from failures[0]
        require(
            not self.command(
                "ps", "-aq", "--filter", "label=aqua.public.restore=" + self.run_id
            ),
            "public_capture_cleanup",
        )
        self.owned.clear()


def capture(context, *, bootstrap=False):
    if not bootstrap:
        context.base()
    started = time.monotonic()
    now = datetime.now(timezone.utc)
    folder = (
        context.vault
        / "archives"
        / ("public-physical-" + now.strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(8))
    )
    require(
        shutil.disk_usage(folder.parent).free > 2 * 1024**3,
        "public_capture_station_space",
    )
    folder.mkdir(exist_ok=False)
    require(folder.resolve(strict=True) == folder, "public_capture_archive_path")
    report = dict(
        passed=False,
        installation=context.identity.installation,
        captureId=folder.name,
        capturedUtc=now.isoformat(),
        identity=context.wal_identity.__dict__,
        bootstrap=bootstrap,
        sourceWritersStoppedByTask=False,
        writersResumed=False,
        automaticPruning=False,
    )
    local = LocalRestore(context)
    failure = cleanup_failure = None
    try:
        head = context.snapshot_head(folder)
        context.facts("bootstrap-status" if bootstrap else "status")
        escrow, recipients = local.unlock()
        pending = folder / "cluster.pending.age"
        with (
            pending.open("xb") as output,
            context.remote("bootstrap-base" if bootstrap else "base") as source,
        ):
            source.stdin.close()
            local.pipeline(
                [
                    [
                        *DOCKER,
                        "exec",
                        "-i",
                        escrow,
                        "/tmp/age",
                        "-r",
                        recipients["authority"],
                    ],
                    [
                        *DOCKER,
                        "exec",
                        "-i",
                        escrow,
                        "/tmp/age",
                        "-r",
                        recipients["app"],
                    ],
                ],
                source.stdout,
                output,
            )
            require(source.wait(timeout=10) == 0, "public_capture_source_incomplete")
            output.flush()
            os.fsync(output.fileno())
        require(
            4096 < pending.stat().st_size < 512 * 1024**2, "public_capture_archive_size"
        )
        base = folder / "cluster.age"
        pending.rename(base)
        source_status = context.facts("bootstrap-status" if bootstrap else "status")
        threshold = lsn(source_status["source_lsn"])
        until = time.monotonic() + 40
        while context.wal.verified_end() < threshold:
            require(time.monotonic() < until, "public_capture_wal_catchup")
            time.sleep(0.2)
        stored, end = context.wal.snapshot(folder / "encrypted-wal-parts")
        require(
            end >= threshold and context.snapshot_head() == head,
            "public_capture_witness_advanced",
        )
        restore_start = time.monotonic()
        pg = local.create("database", True)
        with base.open("rb") as source:
            local.pipeline(
                [
                    [*DOCKER, "exec", "-i", escrow, "/tmp/age", "-d", "-i", "/tmp/app"],
                    [
                        *DOCKER,
                        "exec",
                        "-i",
                        escrow,
                        "/tmp/age",
                        "-d",
                        "-i",
                        "/tmp/authority",
                    ],
                    [
                        *DOCKER,
                        "exec",
                        "-i",
                        pg,
                        "tar",
                        "-xz",
                        "--no-same-owner",
                        "-C",
                        "/var/lib/postgresql/data",
                    ],
                ],
                source,
                subprocess.DEVNULL,
            )
        local.command("exec", pg, "pg_verifybackup", "/var/lib/postgresql/data")
        require(local.replay(pg, stored) == end, "public_capture_original_wal_replay")
        local.command(
            "exec",
            pg,
            "sh",
            "-ec",
            "umask 077; printf 'local all postgres peer\\nlocal all all reject\\n' > /tmp/offline_hba; touch /var/lib/postgresql/data/recovery.signal",
        )
        local.command(
            "exec",
            pg,
            "pg_ctl",
            "-D",
            "/var/lib/postgresql/data",
            "-l",
            "/tmp/offline-postgres.log",
            "-o",
            "-c listen_addresses='' -c unix_socket_directories=/var/run/postgresql -c hba_file=/tmp/offline_hba -c restore_command=false -c synchronous_standby_names='' -c synchronous_commit=local",
            "-w",
            "start",
        )
        replay_state = local.wait_replay(pg, end, context.wal_identity)
        require(
            local.sql(
                pg, "SELECT system_identifier FROM pg_control_system()", "postgres"
            ).decode()
            == context.wal_identity.system_id,
            "public_capture_restored_physical_identity",
        )
        actual = (
            local.sql(
                pg,
                "SELECT installation_id,last_sequence,encode(head_digest,'hex'),acknowledged_sequence,pending_count FROM retirement.checkpoint()",
                "aqua_retirement",
            )
            .decode()
            .split("|")
        )
        signed = context.identity.checked_record(bytes.fromhex(head["head_hex"]))
        require(
            actual
            == [
                context.identity.installation,
                str(signed.sequence),
                signed.event_digest.hex(),
                str(signed.sequence),
                "0",
            ],
            "public_capture_requires_original_closure_reconciliation",
        )
        recovered = {
            schema: commitment(local.sql(pg, inventory_sql(schema), database))
            for schema, database in (
                ("app", "aqua_app"),
                ("retirement", "aqua_retirement"),
            )
        }
        require(
            recovered["app"]["tables"] == 41
            and recovered["retirement"]["tables"] == 6
            and local.sql(pg, "SELECT count(*) FROM app.schema_migrations") == b"10"
            and context.snapshot_head() == head,
            "public_capture_database_or_witness_changed",
        )
        report.update(
            baseSha256=digest(base),
            baseBytes=base.stat().st_size,
            journalSha256=digest(folder / "witness.sqlite3"),
            restored=recovered,
            restoredAppTables=41,
            restoredAuthorityTables=6,
            restoredMigrations=10,
            sourceLsn=source_status["source_lsn"],
            stationLsn=end,
            replayCompleted=replay_state,
            independentHeadMatched=True,
            signedHeadSha256=sha256(bytes.fromhex(head["head_hex"])).hexdigest(),
            sequence=signed.sequence,
            nativeManifestVerified=True,
            bothOriginalRecipientsRequired=True,
            restoreSeconds=round(time.monotonic() - restore_start, 3),
            retainThroughUtc=(now + timedelta(days=30)).isoformat(),
        )
    except BaseException as problem:
        failure = problem
        report["failureType"] = type(problem).__name__
    finally:
        try:
            local.close()
            report["cleanupVerified"] = True
        except BaseException as problem:
            cleanup_failure = problem
            report["cleanupVerified"] = False
            report["cleanupFailureType"] = type(problem).__name__
        report["elapsedSeconds"] = round(time.monotonic() - started, 3)
        if (
            failure is None
            and cleanup_failure is None
            and report.get("independentHeadMatched") is True
        ):
            report["passed"] = True
        save(folder / ("BASE.json" if report["passed"] else "FAILED.json"), report)
    if failure is not None:
        raise failure
    if cleanup_failure is not None:
        raise cleanup_failure
    require(report["passed"], "public_capture_not_qualified")
    return report
