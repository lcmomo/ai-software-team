"""Build a local release zip from the reviewed public file list."""

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import zipfile

if __package__:
    from .build_bundle_manifest import build_manifest, read_release_file
else:
    from build_bundle_manifest import build_manifest, read_release_file


def archive_bytes(root, manifest):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as output:
        for entry in manifest["files"]:
            content = read_release_file(root, entry["path"])
            if len(content) != entry["size"] or sha256(content).hexdigest() != entry["sha256"]:
                raise ValueError(f"Release input changed while packaging: {entry['path']}")
            add_file(output, entry["path"], content)
        lock = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
        add_file(output, "config/bundle.lock.json", lock)
    return archive.getvalue()


def add_file(archive, path, content):
    item = zipfile.ZipInfo(path)
    item.create_system = 3
    mode = 0o100755 if path == "installer/ai-team" else 0o100644
    item.external_attr = mode << 16
    archive.writestr(item, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def publish_archive(path, content):
    fd, staging_path = tempfile.mkstemp(prefix=".ai-team-package-", dir=path.parent)
    staged = Path(staging_path)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        if os.name == "nt":
            staged.rename(path)
        else:
            os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="existing local artifact directory")
    args = parser.parse_args()
    try:
        root = Path(__file__).resolve().parents[1]
        manifest = build_manifest(root)
        data = archive_bytes(root, manifest)
        path = args.output_dir / f"ai-software-team-{manifest['teamVersion']}.zip"
        publish_archive(path, data)
    except (OSError, ValueError) as error:
        print(f"package release: {error}", file=sys.stderr)
        return 1
    print(f"{sha256(data).hexdigest()}  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
