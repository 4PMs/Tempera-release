"""The host data roots: unset they resolve to the folders next to the project, TEMPERA_DATA_DIR moves all three, and an
individual variable wins. The container-side paths never change."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"/input/agent": "attacker", "/input/agent-runs": "agent-runs", "/input/gateway": "gateway"}


def mounts(env):
    out = subprocess.run(["docker", "compose", "-f", "compose.yaml", "config", "--format", "json"], cwd=ROOT,
                         env={**__import__("os").environ, **env}, capture_output=True, text=True, check=True).stdout
    volumes = json.loads(out)["services"]["console"]["volumes"]
    return {v["target"]: v["source"].replace("\\", "/") for v in volumes if v["target"] in TARGETS}


@unittest.skipUnless(shutil.which("docker"), "docker compose is not available")
class DataRoots(unittest.TestCase):
    def test_default_paths_are_unchanged(self):
        found = mounts({"TEMPERA_DATA_DIR": "", "TEMPERA_AGENT_EXPORTS": "", "TEMPERA_AGENT_RUNS": "", "TEMPERA_GATEWAY_EXPORTS": ""})
        for target, folder in TARGETS.items():
            self.assertEqual(Path(found[target]), Path(str(ROOT).replace("\\", "/")) / folder, target)

    def test_one_root_moves_all_three_and_container_paths_stay(self):
        found = mounts({"TEMPERA_DATA_DIR": "D:/tempera-data", "TEMPERA_AGENT_EXPORTS": "", "TEMPERA_AGENT_RUNS": "",
                        "TEMPERA_GATEWAY_EXPORTS": ""})
        self.assertEqual(found, {target: f"D:/tempera-data/{folder}" for target, folder in TARGETS.items()})

    def test_an_individual_variable_wins_over_the_root(self):
        found = mounts({"TEMPERA_DATA_DIR": "D:/tempera-data", "TEMPERA_AGENT_RUNS": "E:/runs",
                        "TEMPERA_AGENT_EXPORTS": "", "TEMPERA_GATEWAY_EXPORTS": ""})
        self.assertEqual(found["/input/agent-runs"], "E:/runs")
        self.assertEqual(found["/input/agent"], "D:/tempera-data/attacker")


class Text(unittest.TestCase):
    def test_no_host_path_is_baked_into_the_compose_file(self):
        text = (ROOT / "deployment" / "docker" / "compose.yaml").read_text(encoding="utf-8")
        for target in TARGETS:
            line = next(row for row in text.splitlines() if row.strip().endswith(f":{target}:ro"))
            self.assertIn("${TEMPERA_DATA_DIR:-.}", line)


if __name__ == "__main__":
    unittest.main()
