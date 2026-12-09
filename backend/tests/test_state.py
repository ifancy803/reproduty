from app.state import TaskStatus, can_transition


def test_valid_state_transitions():
    assert can_transition("DRAFT", "QUEUED")
    assert can_transition("QUEUED", "PREPARING")
    assert can_transition("RUNNING", "EVALUATING")
    assert can_transition("FAILED", "NEEDS_HUMAN")


def test_invalid_state_transitions():
    assert not can_transition("DRAFT", "SUCCEEDED")
    assert not can_transition("SUCCEEDED", "RUNNING")
    assert not can_transition("CANCELLED", "QUEUED")


def test_status_enum_values():
    assert TaskStatus.NEEDS_HUMAN.value == "NEEDS_HUMAN"
