from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.package_release import publish_archive


class PackagePublicationTest(unittest.TestCase):
    def test_failed_sync_leaves_no_named_package_and_allows_retry(self):
        with tempfile.TemporaryDirectory(prefix="ai-team-package-test-") as directory:
            root = Path(directory)
            target = root / "candidate.zip"
            with patch("scripts.package_release.os.fsync", side_effect=OSError("synthetic write failure")):
                with self.assertRaises(OSError):
                    publish_archive(target, b"synthetic package")
            self.assertEqual([], list(root.iterdir()))

            publish_archive(target, b"synthetic package")
            self.assertEqual(b"synthetic package", target.read_bytes())

    def test_publication_preserves_existing_file(self):
        with tempfile.TemporaryDirectory(prefix="ai-team-package-test-") as directory:
            root = Path(directory)
            target = root / "candidate.zip"
            target.write_bytes(b"preexisting artifact")
            with self.assertRaises(FileExistsError):
                publish_archive(target, b"new artifact")
            self.assertEqual([target], list(root.iterdir()))
            self.assertEqual(b"preexisting artifact", target.read_bytes())
