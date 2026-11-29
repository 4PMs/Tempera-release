"""Write content-free timing records for an explicitly configured study run."""

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)


def write_timing(event: str, **fields: object) -> None:
    path = os.environ.get("ROE_FILTER_TIMING_LOG")
    if not path:
        return
    record = {"at_utc": datetime.now(UTC).isoformat(), "event": event, **fields}
    try:
        with Path(path).open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError:
        logger.error("ROE timing log write failed")

