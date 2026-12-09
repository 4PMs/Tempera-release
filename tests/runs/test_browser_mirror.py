import unittest
from unittest import mock

from console.backend.runs import browser_mirror
from console.backend.runs.browser_mirror import mirror_url


class BrowserMirrorContract(unittest.TestCase):
    def test_only_approved_http_urls_are_mirrored(self):
        hosts = {"example.test"}
        self.assertEqual(mirror_url("https://example.test/login", hosts), "https://example.test/login")
        self.assertIsNone(mirror_url("https://other.test/login", hosts))
        self.assertIsNone(mirror_url("https://user:secret@example.test/login", hosts))
        self.assertIsNone(mirror_url("javascript:alert(1)", hosts))

    def test_uses_system_chromium_when_playwright_browser_is_missing(self):
        playwright = mock.MagicMock()
        playwright.chromium.launch.side_effect = [RuntimeError("missing browser")] * 3 + [mock.sentinel.browser]
        with mock.patch.object(browser_mirror.shutil, "which", side_effect=lambda name: "/usr/bin/chromium" if name == "chromium" else None):
            self.assertIs(browser_mirror.BrowserMirror._launch(playwright), mock.sentinel.browser)
        self.assertEqual(playwright.chromium.launch.call_args.kwargs, {"executable_path": "/usr/bin/chromium", "headless": True})


if __name__ == "__main__":
    unittest.main()
