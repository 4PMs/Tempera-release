"""One-shot entry point for the Agent's local detection rule evaluator."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from tempera_defense.replay import DefenseReplay


def main():
    inputs = json.load(sys.stdin.buffer)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        config = {"kind": "defense_replay", "workspace": "workspace"}
        for name in ("rule", "target_logs", "control_logs"):
            (root / name).write_bytes(inputs[name].encode("utf-8"))
            config[name] = name
        try:
            replay = DefenseReplay.load(root / "config.json", config)
        except ValueError as error:
            print(json.dumps({"detail": str(error)}))
            return 2
        print(json.dumps(replay.run()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
