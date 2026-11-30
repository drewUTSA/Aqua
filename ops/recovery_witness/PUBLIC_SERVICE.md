# Public recovery service source

This optional Windows service requires an independently reviewed, pinned
`SERVICE.json`, an already enrolled public installation, its original DPAPI
identities, and a separately qualified physical PostgreSQL recovery base. These
modules do not install a task, enroll an authority, enable closure, or change
source database policy merely by being imported or tested.

`public_station_service` validates the complete package and source-program
bindings before receiving encrypted WAL or answering a checkpoint. The source
must have the exact original system identifier, timeline, application, role and
bounded replication slot. Ordinary mode requires the expected synchronous
replication policy; bootstrap mode is separately limited to initial recovery.

`public_retained_cut` prepares one independent WAL-only snapshot for a new signed
head asynchronously. It verifies the original base, authenticated catalog and
every encrypted WAL part before acknowledgement. Windows handles deny both
write and delete sharing, including a writable mapping created before the handle
was acquired. Snapshot SQLite readers are strictly read-only. The live WAL
writer is not held by these handles. The completed artifact is reused across
reconnects and process restarts after full verification.

The normal reply checks the current publisher generation and journal head under
a fresh short transaction, while all verified base and snapshot bytes remain
held. It does not replay growing WAL history in the publisher's two-second reply
path. Preparation returns the existing pending response until verification
completes. A changed head, owner fence, missing artifact or lost handle refuses
acknowledgement.

The current preparation limits are 128 retained artifact directories (including
failed attempts), 2 GiB of WAL per artifact, at most 32 held files, 512 MiB per
file, and 2 GiB of spare disk beyond the maximum new copy. The reply budget is
250 ms; preparation checks a 120-second budget between bounded verification
operations. That budget does not forcibly interrupt an in-progress filesystem
read. A failed preparation is never accepted solely because its time budget ran
out. A routine acknowledgement does not copy the database or create another
artifact for the same head.

`public_archive` uses a real native PostgreSQL base backup, both original
encryption recipients, and an independent networkless restoration. Success
requires all 41 app tables, six authority tables, ten migrations, original
physical identity, authenticated head, and completed cleanup. A lost Docker
create response is reconciled only against the exact intended name, image and
ownership labels. Cleanup failure produces a failed terminal receipt rather
than a successful backup claim. Only the pinned-tool escrow has an executable
temporary mount; the database temporary mount is non-executable.

`public_runner` verifies every imported source digest before starting children.
On Windows, child processes start suspended until assigned to a Job Object; loss
of the supervisor kills the owned process tree. Health records use unique
temporary files and atomic replacement, so a leftover interrupted write cannot
prevent the next health record.

Artifacts record at least 30 days of required retention and are never pruned
automatically. The source limits are not a measured 30-day capacity guarantee.
Daily physical captures also retain their WAL snapshot. Installation admission
must separately measure realistic workload growth and rollover, check available
disk against the required retention horizon, exercise scheduled invocation and
recovery, and qualify a current-head closure replay. Hitting a limit keeps new
acknowledgements pending; it does not delete recovery history or weaken source
synchronization.

The intended all-writers synchronous policy requires the independent Windows PC
to remain on, signed in, and connected with Docker and the authenticated SSH
transport available. If that station is asleep, shut down or disconnected,
server writes can wait for its durable confirmation. Public activation requires
an actual outage/restart test, bounded employee-facing failure and recovery, and
an explicit operating record for this availability tradeoff. This source does
not provide an unqualified local-commit fallback or prove unattended availability.

Run `python tools/checks/run_public_recovery_tests.py` for 13 Linux models or 23
Windows models. Windows checks exercise actual sharing handles, pre-existing
mapped views, fresh-nonce signed replies, publisher fencing, retained-artifact
reuse, and child/descendant termination. These tests use synthetic local files
and processes; they do not access Docker, enrolled identities, a public server,
or installed tasks. Actual collector, rollover, scheduled-task and public
closure acceptance remain separate operational evidence.
