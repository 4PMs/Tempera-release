import unittest
from unittest import mock

from console.backend.runs.local_gateway import GatewayControllerClient


class GatewayContinuation(unittest.TestCase):
    def test_replaces_a_finalized_controller_session_before_retrying(self):
        client = GatewayControllerClient("http://gateway", "/gateway-evidence")
        client.client.close()
        client.client = mock.MagicMock()
        conflict = mock.Mock(status_code=409)
        created = mock.Mock(status_code=201)
        created.json.return_value = {"gateway_url": "http://gateway/run", "gateway_control_token": "token"}
        client.client.post.side_effect = [conflict, created]
        client.client.delete.return_value = mock.Mock(status_code=204)
        try:
            result = client.start("run-1", "https://example.test")
        finally:
            client.close()
        self.assertEqual(result["gateway_control_token"], "token")
        client.client.delete.assert_called_once_with("http://gateway/api/observer/sessions/run-1")
        self.assertEqual(client.client.post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
