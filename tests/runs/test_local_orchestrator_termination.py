import signal

from console.backend.runs.local_orchestrator import _interrupted_exit_code


def test_cli_sigterm_exit_is_an_interruption():
    assert _interrupted_exit_code(130, stop_requested=False)


def test_process_killed_by_sigterm_is_an_interruption():
    assert _interrupted_exit_code(-signal.SIGTERM, stop_requested=False)


def test_operator_stop_is_not_reported_twice():
    assert not _interrupted_exit_code(130, stop_requested=True)


def test_ordinary_failure_is_not_an_interruption():
    assert not _interrupted_exit_code(1, stop_requested=False)
    assert not _interrupted_exit_code(None, stop_requested=False)
