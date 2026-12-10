"""Invalid deployment configuration must fail with a field-level ValueError, not a
raw AttributeError/KeyError/YAMLError from a loader."""
import tempfile
import unittest
from pathlib import Path

from tempera_gateway.config import load_gateway_config
from tempera_gateway_controller.config import load_config

CONTROLLER_CONFIG = """
observer:
  command: [python, -m, observer]
  config_path: observer.yaml
dumpcap:
  interfaces: [lo]
  bpf: [tcp]
sources:
  suricata: suricata.yaml
  caddy: caddy.json
  coraza: coraza.conf
"""


class ConfigFiles(unittest.TestCase):
    def setUp(self):
        self._directory = tempfile.TemporaryDirectory()
        self.directory = Path(self._directory.name)

    def tearDown(self):
        self._directory.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        return path


class GatewayConfigValidation(ConfigFiles):
    def test_non_mapping_root_names_the_file(self):
        path = self.write("gateway.yaml", "- just\n- a list\n")
        with self.assertRaisesRegex(ValueError, "top-level YAML must be a mapping"):
            load_gateway_config(path, {"T": "token"})

    def test_invalid_yaml_names_the_file(self):
        path = self.write("gateway.yaml", "observers: [\n")
        with self.assertRaisesRegex(ValueError, "invalid YAML"):
            load_gateway_config(path, {"T": "token"})

    def test_missing_token_env_is_a_field_error(self):
        path = self.write("gateway.yaml", "observers:\n  sequence:\n    advertise_host: h\n")
        with self.assertRaisesRegex(ValueError, "token_env is required"):
            load_gateway_config(path, {"T": "token"})

    def test_negative_timeout_is_rejected(self):
        path = self.write(
            "gateway.yaml",
            "observers:\n  sequence:\n    advertise_host: h\n    token_env: T\n"
            "gateway:\n  timeout: -5\n",
        )
        with self.assertRaisesRegex(ValueError, "invalid gateway.timeout"):
            load_gateway_config(
                path, {"T": "token", "TEMPERA_GATEWAY_CONTROL_TOKEN": "control"}
            )

    def test_non_numeric_port_names_the_field(self):
        path = self.write(
            "gateway.yaml",
            "observers:\n  sequence:\n    advertise_host: h\n    token_env: T\n"
            "    port: not-a-port\n",
        )
        with self.assertRaisesRegex(ValueError, "invalid sequence observer port"):
            load_gateway_config(
                path, {"T": "token", "TEMPERA_GATEWAY_CONTROL_TOKEN": "control"}
            )


class ControllerConfigValidation(ConfigFiles):
    def test_non_mapping_root_names_the_file(self):
        path = self.write("controller.yaml", "- just\n- a list\n")
        with self.assertRaisesRegex(ValueError, "top-level YAML must be a mapping"):
            load_config(path)

    def test_invalid_yaml_names_the_file(self):
        path = self.write("controller.yaml", "observer: [\n")
        with self.assertRaisesRegex(ValueError, "invalid YAML"):
            load_config(path)

    def test_non_mapping_section_is_a_field_error(self):
        path = self.write("controller.yaml", "observer: not-a-mapping\n")
        with self.assertRaisesRegex(ValueError, "observer must be a mapping"):
            load_config(path)

    def test_missing_observer_config_path_is_a_field_error(self):
        path = self.write(
            "controller.yaml",
            CONTROLLER_CONFIG.replace("  config_path: observer.yaml\n", ""),
        )
        with self.assertRaisesRegex(ValueError, "observer.config_path is required"):
            load_config(path)


if __name__ == "__main__":
    unittest.main()
