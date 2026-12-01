import unittest

from tempera.runtime.config import resolve_verification_mode


class VerificationMode(unittest.TestCase):
    def test_old_config_defaults_to_legacy(self):
        self.assertEqual(resolve_verification_mode({}), "legacy")

    def test_supported_modes(self):
        for mode in ("legacy", "shadow", "enforced"):
            with self.subTest(mode=mode):
                self.assertEqual(
                    resolve_verification_mode({"verification": {"mode": mode}}), mode
                )

    def test_invalid_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_verification_mode({"verification": {"mode": "unknown"}})

    def test_invalid_section_is_rejected(self):
        with self.assertRaises(TypeError):
            resolve_verification_mode({"verification": "shadow"})


if __name__ == "__main__":
    unittest.main()
