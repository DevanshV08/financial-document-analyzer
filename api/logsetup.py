from __future__ import annotations
import json, sys
from datetime import datetime
from loguru import logger
from .config import settings

def _serialize(record: dict) -> str:
    payload = {
        "ts": datetime.utcnow().isoformat(timespec="milliseconds") + "Z",
        "level": record["level"].name,
        "msg": record["message"],
        "module": record["module"],
        "func": record["function"],
        "line": record["line"],
    }
    req_id = record["extra"].get("request_id")
    if req_id:
        payload["request_id"] = req_id
    return json.dumps(payload, ensure_ascii=False)

def setup_logging() -> None:
    logger.remove()
    level = settings.LOG_LEVEL.upper()
    # Built-in JSON output; includes time, level, message, and any `extra`
    logger.add(
        sys.stdout,
        level=level,
        backtrace=False,
        enqueue=True,
        serialize=True,   # <-- key change: JSON, no fragile format string
    )
