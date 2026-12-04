"""Integrity and offline behaviour of the pinned engine archive cache."""

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup


class PrebuiltIntegrityTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.archive = Path(scratch.name) / setup.PREBUILT_ASSET
        self.marker = self.archive.with_name(self.archive.name + ".done")
        self.content = b"fixture pinned release archive"
        pin = hashlib.sha256(self.content).hexdigest()
        self.pin = patch.dict(setup.PREBUILT_SHA256, {self.archive.name: pin})
        self.pin.start()
        self.addCleanup(self.pin.stop)

    def test_prefetched_archive_is_verified_before_any_http_request(self):
        self.archive.write_bytes(self.content)
        with patch.object(setup.urllib.request, "urlopen") as http, patch.object(setup, "download") as download:
            self.assertTrue(setup.download_prebuilt(setup.PREBUILT_URL, self.archive, "Engine"))
            http.assert_not_called()
            download.assert_not_called()

    def test_cache_on_a_mirror_requires_a_valid_pin(self):
        self.archive.write_bytes(self.content)
        with (patch.dict(os.environ, {"STRATA_PREBUILT_SHA256": "unapproved"}),
              patch.object(setup.urllib.request, "urlopen") as http, patch.object(setup, "download") as download):
            self.assertFalse(setup.download_prebuilt("https://mirror.invalid/", self.archive, "Engine"))
            self.assertEqual(self.archive.read_bytes(), self.content)
            http.assert_not_called()
            download.assert_not_called()

    def test_bad_cache_does_not_mask_the_pinned_release(self):
        self.archive.write_bytes(b"corrupt")
        self.marker.touch()

        def redownload(url, archive, what):
            self.assertEqual(url, setup.PREBUILT_URL + archive.name)
            self.assertFalse(archive.exists())
            self.assertFalse(self.marker.exists())
            archive.write_bytes(self.content)

        with patch.object(setup.urllib.request, "urlopen") as http, patch.object(setup, "download", side_effect=redownload):
            self.assertTrue(setup.download_prebuilt(setup.PREBUILT_URL, self.archive, "Engine"))
            request = http.call_args.args[0]
            self.assertEqual(request.full_url, setup.PREBUILT_URL + self.archive.name)
            self.assertEqual(request.get_method(), "HEAD")

    def test_wrong_bytes_from_the_pinned_url_are_rejected(self):
        def download(url, archive, what):
            archive.write_bytes(b"corrupt")
            self.marker.touch()

        with patch.object(setup.urllib.request, "urlopen"), patch.object(setup, "download", side_effect=download):
            with self.assertRaises(SystemExit):
                setup.download_prebuilt(setup.PREBUILT_URL, self.archive, "Engine")
        self.assertFalse(self.archive.exists())
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
