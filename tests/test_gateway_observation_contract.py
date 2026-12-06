import requests
from unittest.mock import Mock, patch

from tempera_gateway.web import GATEWAY_UPSTREAM_STATUS_HEADER, create_app


def _app(events):
    return create_app(
        "https://target.test",
        "run-1",
        "agent",
        lambda _event: None,
        unified_event_sink=lambda rows: events.extend(rows),
        sequence_allocator=Mock(next=Mock(return_value=0)),
    )


def test_real_target_5xx_is_recorded_as_a_real_response():
    events = []
    response = Mock(status_code=503, content=b"target error")
    response.raw.headers.items.return_value = []

    with patch("tempera_gateway.web.requests.request", return_value=response):
        result = _app(events).test_client().get("/health")

    assert result.status_code == 503
    assert result.headers[GATEWAY_UPSTREAM_STATUS_HEADER] == "response"
    assert [event["event_type"] for event in events] == [
        "dispatch_confirmed", "response_received",
    ]
    assert events[1]["attributes"]["status"] == 503


def test_gateway_upstream_failure_is_not_recorded_as_a_target_response():
    events = []
    with patch("tempera_gateway.web.requests.request", side_effect=requests.ConnectionError("offline")):
        result = _app(events).test_client().get("/health")

    assert result.status_code == 502
    assert result.headers[GATEWAY_UPSTREAM_STATUS_HEADER] == "unavailable"
    assert [event["event_type"] for event in events] == ["dispatch_uncertain"]
    assert events[0]["attributes"]["upstream_error"] == "ConnectionError"
