import unittest

from console.backend.runs.browser_mirror import mirror_url


class BrowserMirrorContract(unittest.TestCase):
    def test_only_approved_http_urls_are_mirrored(self):
        hosts = {"example.test"}
        self.assertEqual(mirror_url("https://example.test/login", hosts), "https://example.test/login")
        self.assertIsNone(mirror_url("https://other.test/login", hosts))
        self.assertIsNone(mirror_url("https://user:secret@example.test/login", hosts))
        self.assertIsNone(mirror_url("javascript:alert(1)", hosts))


if __name__ == "__main__":
    unittest.main()
