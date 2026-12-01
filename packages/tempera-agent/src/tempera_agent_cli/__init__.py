"""Stable console-script bootstrap for environments with another ``tempera`` package."""
from __future__ import annotations

import sys
from pathlib import Path

# The project package is named ``tempera`` for backwards compatibility. Put the
# installed/editable project root first so an unrelated package with the same
# import name cannot shadow it when the console script is launched.
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from .cli import main

__all__ = ["main"]
