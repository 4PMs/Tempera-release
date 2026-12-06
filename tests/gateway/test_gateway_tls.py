import unittest
from unittest.mock import Mock, patch

from tempera_gateway.web import create_app


class GatewayTLS(unittest.TestCase):
    def test_explicit_ca_bundle_is_passed_to_requests_without_disabling_verification(self):
        response = Mock(status_code=200, content=b"ok")
        response.raw.headers.items.return_value = []
        app = create_app(
            "https://target.test",
            "run-1",
            "agent",
            lambda _event: None,
            tls={"verify": "/approved/ca-bundle.pem"},
            sequence_allocator=Mock(next=Mock(return_value=0)),
        )

        with patch("tempera_gateway.web.requests.request", return_value=response) as request:
            result = app.test_client().get("/health")

        self.assertEqual(result.status_code, 200)
        self.assertEqual(request.call_args.kwargs["verify"], "/approved/ca-bundle.pem")

    def test_tls_verify_rejects_empty_string(self):
        with self.assertRaises(ValueError):
            create_app("https://target.test", "run-1", "agent", lambda _event: None, tls={"verify": ""})


if __name__ == "__main__":
    unittest.main()
