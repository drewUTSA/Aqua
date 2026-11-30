"""Archive admission must reject unsafe alternatives before any Docker call."""

import hashlib
import io
import json
import tarfile
import unittest
from unittest import mock
import zipfile

import package_policy as policy
import run


def raw_json(value):
    return json.dumps(value, sort_keys=True).encode()


def fixture(
    *, two=False, tag=False, extra=False, corrupt=False, root=False, naming=None
):
    blobs = {}

    def blob(raw, kind):
        digest = hashlib.sha256(raw).hexdigest()
        blobs["blobs/sha256/" + digest] = raw
        return {
            "digest": "sha256:" + digest,
            "size": len(raw),
            "mediaType": policy.OCI + kind,
        }

    def annotate(value, location):
        if naming and naming[0] == location:
            value["annotations"] = {naming[1]: "unrelated-product:latest"}
        return value

    layer = blob(b"test layer (not executed)", "layer.v1.tar+gzip")
    config = blob(
        raw_json(
            annotate(
                {
                    "os": "linux",
                    "architecture": "amd64",
                    "config": annotate(
                        {
                            "User": "0:0" if root else "1000:1000",
                            "WorkingDir": "/app",
                        },
                        "runtime",
                    ),
                    "rootfs": {"type": "layers", "diff_ids": ["sha256:" + "f" * 64]},
                },
                "config",
            )
        ),
        "config.v1+json",
    )
    manifest = blob(
        raw_json(
            annotate(
                {"schemaVersion": 2, "config": config, "layers": [layer]}, "manifest"
            )
        ),
        "manifest.v1+json",
    )
    image = manifest["digest"]
    annotate(manifest, "descriptor")
    files = {
        "oci-layout": raw_json({"imageLayoutVersion": "1.0.0"}),
        "index.json": raw_json(
            annotate(
                {"schemaVersion": 2, "manifests": [manifest] * (2 if two else 1)},
                "index",
            )
        ),
        "manifest.json": raw_json(
            [
                {
                    "Config": "blobs/sha256/" + config["digest"][7:],
                    "RepoTags": ["unsafe:latest"] if tag else None,
                    "Layers": ["blobs/sha256/" + layer["digest"][7:]],
                }
            ]
            * (2 if two else 1)
        ),
        **blobs,
    }
    if extra:
        files["unexpected-secret"] = b"never load this"
    if corrupt:
        files["blobs/sha256/" + layer["digest"][7:]] = b"changed blob"
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        for name, raw in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
    return image, output.getvalue()


def kit(image, blob, *, old=False, fallback=False, digest=None):
    source = {"candidate_image": image}
    if not old:
        source["release_policy"] = {
            "contract": policy.CONTRACT,
            "backend_count": 1,
            "on_failure": "maintenance",
        }
    if fallback:
        source["fallback_image"] = next(iter(policy.LEGACY_IMAGES))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("backend/SOURCE.json", raw_json(source))
        archive.writestr("backend/schema10-backends.tar", blob)
        archive.writestr(
            "MANIFEST.json",
            raw_json(
                {
                    "files": {
                        "backend/schema10-backends.tar": digest
                        or hashlib.sha256(blob).hexdigest()
                    }
                }
            ),
        )
    output.seek(0)
    return zipfile.ZipFile(output)


class PackagePolicyTests(unittest.TestCase):
    def test_oci_naming_annotations_refused_before_docker(self):
        for location in ("index", "descriptor", "manifest", "config", "runtime"):
            for key in policy.NAMING_KEYS:
                with self.subTest(location=location, key=key):
                    image, blob = fixture(naming=(location, key))
                    with (
                        kit(image, blob) as archive,
                        mock.patch.object(run, "docker") as docker,
                    ):
                        with self.assertRaisesRegex(
                            ValueError, "image naming metadata"
                        ):
                            run.images(archive, "opal")
                        docker.assert_not_called()

    def test_alternate_repo_tags_and_nested_naming_fields_refused(self):
        for value in (
            {"repoTags": ["unrelated-product:latest"]},
            {
                "config": {
                    "Labels": {"io.containerd.image.name": "unrelated-product:latest"}
                }
            },
            {
                "manifests": [
                    {
                        "annotations": {
                            "org.opencontainers.image.ref.name": "unrelated-product:latest"
                        }
                    }
                ]
            },
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                policy.metadata(raw_json(value))

    def test_exact_single_backend_admitted_without_commands(self):
        image, blob = fixture()
        with kit(image, blob) as archive, mock.patch.object(run, "docker") as docker:
            self.assertEqual(policy.admit_backend(archive), (image, blob))
            docker.assert_not_called()

    def test_unsafe_archives_refused_before_docker(self):
        for change in (
            {"two": True},
            {"tag": True},
            {"extra": True},
            {"corrupt": True},
            {"root": True},
        ):
            with self.subTest(change=change):
                image, blob = fixture(**change)
                with (
                    kit(image, blob) as archive,
                    mock.patch.object(run, "docker") as docker,
                ):
                    with self.assertRaises(ValueError):
                        run.images(archive, "opal")
                    docker.assert_not_called()

    def test_historical_fallback_and_changed_transfer_refused(self):
        image, blob = fixture()
        for change in ({"old": True}, {"fallback": True}, {"digest": "0" * 64}):
            with self.subTest(change=change), kit(image, blob, **change) as archive:
                with mock.patch.object(run, "docker") as docker:
                    with self.assertRaises(ValueError):
                        run.images(archive, "opal")
                    docker.assert_not_called()
        for retired in policy.LEGACY_IMAGES:
            with kit(retired, blob) as archive:
                with self.assertRaisesRegex(ValueError, "retired"):
                    policy.admit_backend(archive)

    def test_image_identity_and_truncated_archive_refused(self):
        image, blob = fixture()
        with kit("sha256:" + "e" * 64, blob) as archive:
            with self.assertRaisesRegex(ValueError, "identity"):
                policy.admit_backend(archive)
        with kit(image, blob[:512]) as archive:
            with self.assertRaisesRegex(ValueError, "unreadable backend archive"):
                policy.admit_backend(archive)


if __name__ == "__main__":
    unittest.main()
