from console.backend.page_reads import _normalise_event_tag


def test_normalise_event_tag_flattens_coordinator_action_attack_fields():
    row = {
        "event": "action_attempt",
        "action": {
            "path": "/login",
            "attack": {
                "techniqueId": "T1078",
                "tacticId": "TA0001",
                "techniqueName": "Valid Accounts",
            },
        },
    }

    assert _normalise_event_tag(row) == {
        **row,
        "technique_id": "T1078",
        "tactic_id": "TA0001",
        "technique_name": "Valid Accounts",
    }


def test_normalise_event_tag_does_not_invent_missing_tags():
    row = {"event": "action_attempt", "action": {"path": "/login"}}

    assert _normalise_event_tag(row) is row
