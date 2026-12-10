import sys
import unittest
from pathlib import Path

CONTROLLER = Path(__file__).resolve().parents[1] / "apps" / "gateway" / "controller"
sys.path.insert(0, str(CONTROLLER))

from tempera_gateway_controller.auth_profiles import build_headers


class AuthProfileExtraHeaderTests(unittest.TestCase):
    def test_cookie_profile_can_add_research_identification_header(self):
        headers = build_headers(
            "cookie",
            {
                "cookie": "session=secret",
                "header_name": "X-HackerOne-Research",
                "value": "entity08",
            },
        )

        self.assertEqual(
            headers,
            {
                "Cookie": "session=secret",
                "X-HackerOne-Research": "entity08",
            },
        )


if __name__ == "__main__":
    unittest.main()
