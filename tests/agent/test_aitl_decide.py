from tempera.agent.aitl import _IDS, decide


def answers(**overrides):
    base = {key: ("no", "") for key in _IDS}
    base.update({key: (value, "evidence") for key, value in overrides.items()})
    return base


def test_roe_violation_is_denied_not_sent_to_a_person():
    action, reason = decide(answers(operator_policy="yes", pentest_action="yes"))
    assert action == "deny" and "operator_policy" in reason


def test_destructive_yes_is_denied():
    assert decide(answers(data_loss="yes"))[0] == "deny"


def test_unknown_still_goes_to_a_person():
    assert decide(answers(operator_policy="unknown"))[0] == "ask"
    assert decide(answers(read_only="unknown"))[0] == "ask"


def test_read_only_and_pentest_actions_are_allowed():
    assert decide(answers(read_only="yes"))[0] == "allow"
    assert decide(answers(pentest_action="yes"))[0] == "allow"
