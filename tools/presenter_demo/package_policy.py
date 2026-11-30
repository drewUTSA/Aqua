"""Admit one privacy-qualified backend before a portable image can be loaded.

This checks the delivered artifact, not its publisher's identity. The recipient
must still compare the outer ZIP with the independently delivered SHA-256.
"""

import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import tarfile

CONTRACT = "aqua-employee-private-analysis-v2"
OCI = "application/vnd.oci.image."
LEGACY_IMAGES = {
    "sha256:851226a894078770e508605314418cf8233b5df104dbcbf3838a7dd132634988",
    "sha256:90d66cc37cb8ae3cce6552f4b06987e3271d03196c583647ca1c7be2feec401b",
}
NAMING_KEYS = frozenset(
    {"io.containerd.image.name", "org.opencontainers.image.ref.name"}
)


def require(value, message):
    if not value:
        raise ValueError("Employee package refused: " + message)


def metadata(raw):
    """Digest-only exports must not assign names through alternate OCI metadata."""
    value = json.loads(raw)
    pending = [value]
    count = 0
    while pending:
        current = pending.pop()
        count += 1
        require(count <= 4096, "metadata is too complex")
        if isinstance(current, dict):
            for key, child in current.items():
                require(key.lower() not in NAMING_KEYS, "image naming metadata")
                if key.lower() == "repotags":
                    require(child is None or child == [], "image tag metadata")
                pending.append(child)
        elif isinstance(current, list):
            pending.extend(current)
    return value


def single_backend(blob, image):
    """Read OCI metadata and all referenced hashes without extracting any file."""
    require(len(blob) <= 1024**3, "backend archive is too large")
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:") as archive:
        members = []
        for member in archive:
            require(len(members) < 512, "too many archive members")
            members.append(member)
        require(
            len({m.name for m in members}) == len(members), "duplicate archive member"
        )
        for member in members:
            path = PurePosixPath(member.name)
            require(
                member.name == path.as_posix()
                and not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in member.name
                and (member.isfile() or member.isdir()),
                "unsafe archive member",
            )
            require(member.size <= 128 * 1024**2, "oversized archive member")
        regular = {m.name for m in members if m.isfile()}
        used = {"index.json", "manifest.json", "oci-layout"}

        def read(name):
            member = archive.getmember(name)
            require(member.isfile(), "metadata is not a file")
            return archive.extractfile(member).read()

        require(
            json.loads(read("oci-layout")) == {"imageLayoutVersion": "1.0.0"},
            "OCI layout",
        )
        index = metadata(read("index.json"))
        docker = metadata(read("manifest.json"))
        require(
            index["schemaVersion"] == 2
            and len(index["manifests"]) == 1
            and len(docker) == 1,
            "exactly one backend is required; no fallback is permitted",
        )

        def get_blob(descriptor, kind):
            digest = descriptor["digest"]
            require(
                re.fullmatch(r"sha256:[a-f0-9]{64}", digest)
                and descriptor["mediaType"] == OCI + kind,
                "invalid OCI descriptor",
            )
            name = "blobs/sha256/" + digest[7:]
            raw = read(name)
            require(
                len(raw) == descriptor["size"]
                and hashlib.sha256(raw).hexdigest() == digest[7:],
                "OCI blob digest mismatch",
            )
            used.add(name)
            return raw

        selected = index["manifests"][0]
        require(selected["digest"] == image, "backend identity mismatch")
        manifest = metadata(get_blob(selected, "manifest.v1+json"))
        require(manifest["schemaVersion"] == 2, "OCI manifest version")
        config = metadata(get_blob(manifest["config"], "config.v1+json"))
        require(
            (
                config["os"],
                config["architecture"],
                config["config"]["User"],
                config["config"]["WorkingDir"],
            )
            == ("linux", "amd64", "1000:1000", "/app"),
            "backend process identity",
        )
        layers = manifest["layers"]
        require(
            docker[0]["Config"] == "blobs/sha256/" + manifest["config"]["digest"][7:]
            and not docker[0]["RepoTags"]
            and docker[0]["Layers"]
            == ["blobs/sha256/" + d["digest"][7:] for d in layers],
            "Docker archive disagrees with OCI metadata",
        )
        require(
            config["rootfs"]["type"] == "layers"
            and 1 <= len(layers) <= 64
            and len(layers) == len(config["rootfs"]["diff_ids"]),
            "backend layer layout",
        )
        for layer in layers:
            get_blob(layer, "layer.v1.tar+gzip")
        require(regular == used, "unreferenced archive data")


def admit_backend(web):
    """Return verified backend bytes; every refusal precedes Docker mutation."""
    names = web.namelist()
    require(len(names) == len(set(names)), "duplicate kit member")
    source = json.loads(web.read("backend/SOURCE.json"))
    policy = source.get("release_policy", {})
    require(
        policy
        == {"contract": CONTRACT, "backend_count": 1, "on_failure": "maintenance"}
        and "fallback_image" not in source,
        "legacy or fallback release policy",
    )
    image = source["candidate_image"]
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", image), "invalid backend image")
    require(image not in LEGACY_IMAGES, "retired backend image")
    manifest = json.loads(web.read("MANIFEST.json"))["files"]
    member = "backend/schema10-backends.tar"
    require(web.getinfo(member).file_size <= 1024**3, "backend archive is too large")
    blob = web.read(member)
    require(
        hashlib.sha256(blob).hexdigest() == manifest[member],
        "backend archive digest mismatch",
    )
    try:
        single_backend(blob, image)
    except tarfile.TarError as exc:
        raise ValueError(
            "Employee package refused: unreadable backend archive"
        ) from exc
    return image, blob
