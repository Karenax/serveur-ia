"""Checks du téléchargement à la demande du navigateur, sans réseau réel."""
import hashlib
import io
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

import browser_runtime
from browser_runtime import BROWSER_ROUTE, BrowserRuntimeError
from desktop_browser import BrowserError, DesktopBrowser
from opencode_desktop import for_profile

PAYLOAD = (("node/node.exe", b"node-exe"),
           ("node_modules/playwright-core/package.json", b"module"),
           ("kiara_browser.cjs", b"helper"),
           ("chromium/chrome-headless-shell.exe", b"chrome-headless-shell"))


def archive(entries=PAYLOAD):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:xz") as target:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            if data is None:
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                target.addfile(info)
                continue
            info.size = len(data)
            info.mode = 0o644
            target.addfile(info, io.BytesIO(data))
    return stream.getvalue()


def package(entries=PAYLOAD):
    data = archive(entries)
    return data, hashlib.sha256(data).hexdigest()


class Remote:
    def __init__(self, data=None, error=None):
        self.data = data
        self.error = error
        self.calls = []

    def open(self, path):
        self.calls.append(path)
        if self.error is not None:
            raise self.error
        assert path == BROWSER_ROUTE, path
        return io.BytesIO(self.data)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.local = Path(self.directory.name) / "local"
        self.local.mkdir()

    def install(self, data, digest, remote=None):
        remote = remote or Remote(data)
        root = browser_runtime.ensure(remote, digest=digest, size=len(data),
                                      local_app_data=str(self.local))
        return root, remote

    def test_downloads_and_installs_into_the_shared_cache(self):
        data, digest = package()
        root, remote = self.install(data, digest)
        self.assertEqual(root, self.local / "Kiara" / "Navigateur" / digest / "browser")
        self.assertTrue(browser_runtime.complete(root))
        self.assertEqual((root / "node" / "node.exe").read_bytes(), b"node-exe")
        self.assertEqual((root / "kiara_browser.cjs").read_bytes(), b"helper")
        self.assertEqual(remote.calls, [BROWSER_ROUTE])

    def test_installed_cache_is_reused_without_any_contact(self):
        data, digest = package()
        root, _ = self.install(data, digest)
        remote = Remote(error=AssertionError("aucun contact attendu"))
        again = browser_runtime.ensure(remote, digest=digest, size=len(data),
                                       local_app_data=str(self.local))
        self.assertEqual(again, root)
        self.assertEqual(remote.calls, [])

    def test_exact_size_and_digest_are_mandatory(self):
        data, digest = package()
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(data), digest=digest, size=len(data) - 1,
                                   local_app_data=str(self.local))
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(data), digest="0" * 64, size=len(data),
                                   local_app_data=str(self.local))
        self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())
        self.assertEqual([p for p in self.local.rglob("browser-*")], [])

    def test_unconfigured_package_is_refused(self):
        with mock.patch.object(browser_runtime, "BROWSER_SHA256", ""), \
                mock.patch.object(browser_runtime, "BROWSER_BYTES", 0):
            with self.assertRaises(BrowserRuntimeError):
                browser_runtime.ensure(Remote(b"data"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LOCALAPPDATA", None)
            with self.assertRaises(BrowserRuntimeError):
                browser_runtime.ensure(Remote(b"data"), digest="a" * 64, size=4)

    def test_absolute_traversal_and_links_are_refused(self):
        cases = [
            (("/evil.exe", b"x"),),
            (("../evil.exe", b"x"),),
            (("C:/evil.exe", b"x"),),
            (("node\\node.exe", b"x"),),
        ]
        for extra in cases:
            data, digest = package(PAYLOAD + extra)
            with self.assertRaises(BrowserRuntimeError):
                browser_runtime.ensure(Remote(data), digest=digest, size=len(data),
                                       local_app_data=str(self.local))
            self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())
            self.assertFalse(any(self.local.rglob("evil.exe")))
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w:xz") as target:
                for name, content in PAYLOAD:
                    info = tarfile.TarInfo(name)
                    if content is None:
                        info.type = tarfile.DIRTYPE
                        target.addfile(info)
                    else:
                        info.size = len(content)
                        target.addfile(info, io.BytesIO(content))
                link = tarfile.TarInfo("node/link")
                link.type = kind
                link.linkname = "node.exe"
                target.addfile(link)
            data = stream.getvalue()
            digest = hashlib.sha256(data).hexdigest()
            with self.assertRaises(BrowserRuntimeError):
                browser_runtime.ensure(Remote(data), digest=digest, size=len(data),
                                       local_app_data=str(self.local))
            self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())

    def test_archive_without_a_parent_directory_and_with_every_component(self):
        data, digest = package()
        root, _ = self.install(data, digest)
        self.assertEqual(sorted(path.name for path in root.iterdir()),
                         ["chromium", "kiara_browser.cjs", "node", "node_modules"])

    def test_missing_component_is_refused(self):
        entries = tuple(entry for entry in PAYLOAD
                        if entry[0] != "chromium/chrome-headless-shell.exe")
        data, digest = package(entries)
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(data), digest=digest, size=len(data),
                                   local_app_data=str(self.local))
        self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())

    def test_components_must_be_regular_files(self):
        missing = "node_modules/playwright-core/package.json"
        entries = tuple(entry for entry in PAYLOAD if entry[0] != missing)
        data, digest = package(entries)
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(data), digest=digest, size=len(data),
                                   local_app_data=str(self.local))
        self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())
        # Un répertoire portant le nom attendu ne vaut pas le fichier exigé.
        folder = tuple(entries) + ((missing, None),)
        data, digest = package(folder)
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(data), digest=digest, size=len(data),
                                   local_app_data=str(self.local))
        self.assertFalse(browser_runtime.cache_directory(digest, self.local).exists())
        root = browser_runtime.cache_directory(digest, self.local)
        root.mkdir(parents=True)
        (root / "node").mkdir()
        (root / "node" / "node.exe").write_bytes(b"node-exe")
        (root / "kiara_browser.cjs").write_bytes(b"helper")
        (root / "chromium").mkdir()
        (root / "chromium" / "chrome-headless-shell.exe").write_bytes(b"chrome")
        (root / "node_modules" / "playwright-core").mkdir(parents=True)
        self.assertFalse(browser_runtime.complete(root))

    def test_incomplete_cache_is_never_used(self):
        data, digest = package()
        root = browser_runtime.cache_directory(digest, self.local)
        root.mkdir(parents=True)
        (root / "node").mkdir()
        (root / "kiara_browser.cjs").write_bytes(b"tronque")
        installed, _ = self.install(data, digest)
        self.assertEqual(installed, root)
        self.assertTrue(browser_runtime.complete(root))
        self.assertEqual((root / "node" / "node.exe").read_bytes(), b"node-exe")

    def test_failed_download_leaves_no_usable_cache(self):
        data, digest = package()
        root = browser_runtime.cache_directory(digest, self.local)
        root.mkdir(parents=True)
        (root / "kiara_browser.cjs").write_bytes(b"tronque")
        with self.assertRaises(BrowserRuntimeError):
            browser_runtime.ensure(Remote(error=OSError("coupure")), digest=digest,
                                   size=len(data), local_app_data=str(self.local))
        self.assertFalse(browser_runtime.complete(root))
        with self.assertRaises(BrowserError):
            with mock.patch.object(DesktopBrowser, "installed", return_value=False):
                DesktopBrowser(self.local, self.local / "p", self.local / "d").open()

    def test_first_open_uses_the_downloaded_runtime(self):
        data, digest = package()
        with mock.patch.object(browser_runtime, "BROWSER_SHA256", digest), \
                mock.patch.object(browser_runtime, "BROWSER_BYTES", len(data)), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.local)}):
            browser = DesktopBrowser(self.local / "exe", self.local / "profil",
                                     self.local / "downloads", remote=Remote(data))
            self.assertFalse(browser.installed())
            browser._prepare()
            root = browser_runtime.cache_directory(digest, self.local)
            self.assertTrue(browser.installed())
            self.assertEqual(browser.node, root / "node" / "node.exe")
            self.assertEqual(browser.script, root / "kiara_browser.cjs")
            self.assertEqual(browser._executable(),
                             root / "chromium" / "chrome-headless-shell.exe")

    def test_frozen_bureau_keeps_the_browser_for_a_deferred_download(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "bureau.dpapi"
            with mock.patch.dict(os.environ, {
                    "KIARA_OPENCODE_PROFILE": "bureau",
                    "KIARA_OPENCODE_EXE": str(Path(folder) / "opencode.exe"),
                    "USERPROFILE": folder, "HOME": folder}), \
                    mock.patch.object(DesktopBrowser, "installed", return_value=False), \
                    mock.patch("sys.frozen", True, create=True):
                engine = for_profile(Remote(), profile, lambda payload, **_: payload)
            self.addCleanup(engine.close)
            self.assertIsNotNone(engine.browser)
            self.assertIsNotNone(engine.browser.remote)
            self.assertEqual(engine.browser.remote.calls, [])

    def test_release_build_without_open_browser_has_no_browser(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "bureau.dpapi"
            with mock.patch.dict(os.environ, {
                    "KIARA_OPENCODE_PROFILE": "bureau",
                    "KIARA_OPENCODE_EXE": str(Path(folder) / "opencode.exe"),
                    "USERPROFILE": folder, "HOME": folder}), \
                    mock.patch.object(DesktopBrowser, "installed", return_value=False), \
                    mock.patch("sys.frozen", True, create=True):
                engine = for_profile(mock.Mock(open=None), profile, lambda payload, **_: payload)
            self.addCleanup(engine.close)
            self.assertIsNone(engine.browser)


if __name__ == "__main__":
    unittest.main()
