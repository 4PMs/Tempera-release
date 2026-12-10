import subprocess
import unittest

from tempera_gateway_controller.observer import ProcessLauncher


class FakeProcess:
    def __init__(self, waits):
        self.waits = list(waits)
        self.returncode = None
        self.stdin = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return None

    def wait(self, timeout=None):
        outcome = self.waits.pop(0)
        if outcome == "timeout":
            raise subprocess.TimeoutExpired("observer", timeout)
        self.returncode = outcome
        return outcome

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


class UnkillableChild(unittest.TestCase):
    def test_failed_start_keeps_the_original_error(self):
        process = FakeProcess(["timeout", "timeout"])
        ProcessLauncher._terminate_failed_start(process)
        self.assertTrue(process.killed)

    def test_stop_reports_forced_termination_instead_of_raising(self):
        launcher = ProcessLauncher()
        process = FakeProcess(["timeout", "timeout"])
        launcher._processes["popen:1"] = process

        result = launcher.stop(
            {"pid": 1, "identity": "popen:1"}, timeout=0.01
        )

        self.assertTrue(result["forced"])
        self.assertIn("warning", result)
        self.assertTrue(result["identity_verified"])


if __name__ == "__main__":
    unittest.main()
