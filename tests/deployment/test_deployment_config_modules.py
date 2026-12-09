"""Every module a deployment config tells a process to start must exist under the import roots the Docker image sets.

Health checks passed while the Gateway observer could not start (its config named a module path that the apps/ layout had
removed), so every Console Run failed at session start. This test reads the configs the image ships and resolves each module
the way the image's PYTHONPATH would."""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIGS = ROOT / "deployment" / "config"


def image_roots():
    """The PYTHONPATH entries the Dockerfile sets, as repository paths."""
    text = (ROOT / "deployment" / "docker" / "Dockerfile").read_text(encoding="utf-8")
    value = re.search(r"PYTHONPATH=(\S+)", text).group(1)
    return [ROOT / entry.replace("/opt/tempera/", "").strip("/") for entry in value.split(":") if entry]


def resolves(module: str, roots) -> bool:
    parts = module.split(".")
    return any((root.joinpath(*parts).is_dir() and root.joinpath(*parts, "__init__.py").exists())
               or root.joinpath(*parts[:-1], parts[-1] + ".py").exists() for root in roots)


class DeploymentConfigModules(unittest.TestCase):
    def test_observer_command_and_plugin_modules_exist_in_the_image(self):
        roots = image_roots()
        self.assertTrue(roots)
        checked = 0
        for path in sorted(CONFIGS.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            command = (data.get("observer") or {}).get("command") if isinstance(data.get("observer"), dict) else None
            if command and "-m" in command:
                module = command[command.index("-m") + 1]
                self.assertTrue(resolves(module, roots), f"{path.name}: `python -m {module}` is not importable in the image")
                checked += 1
            plugin = (data.get("observer") or {}).get("plugin") if isinstance(data.get("observer"), dict) else None
            if isinstance(plugin, str):
                module = plugin.split(":")[0]
                self.assertTrue(resolves(module, roots), f"{path.name}: plugin module {module} is not importable in the image")
                checked += 1
        self.assertGreaterEqual(checked, 4)

    def test_compose_service_modules_exist_in_the_image(self):
        roots = image_roots()
        text = (ROOT / "deployment" / "docker" / "compose.yaml").read_text(encoding="utf-8")
        for module in re.findall(r"python -m ([A-Za-z0-9_.]+)", text):
            self.assertTrue(resolves(module, roots), f"compose starts `python -m {module}`, which the image cannot import")


if __name__ == "__main__":
    unittest.main()
