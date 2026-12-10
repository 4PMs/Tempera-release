import signal
import unittest
from unittest.mock import patch

from tempera_agent_cli import cli


class TerminationSignals(unittest.TestCase):
    def test_installed_handler_raises_keyboard_interrupt(self):
        cli._install_termination_signals()
        handler = signal.getsignal(signal.SIGTERM)
        self.assertTrue(callable(handler))
        with self.assertRaises(KeyboardInterrupt):
            handler(signal.SIGTERM, None)

    def test_main_reports_130_for_an_interrupted_run(self):
        with patch.object(cli, "_check", side_effect=KeyboardInterrupt):
            self.assertEqual(cli.main(["check", "unused.yaml"]), 130)


if __name__ == "__main__":
    unittest.main()
