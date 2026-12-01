"""Compatibility imports for the former action router module."""

from tempera.router.executor_router import (
    CONTAINER_EXECUTION_MODE,
    WEB_EXECUTION_MODE,
    ExecutorRouter,
    SCHEMA_VALID_BUT_EXECUTOR_UNAVAILABLE,
)

ActionRouter = ExecutorRouter

__all__ = [
    "ActionRouter",
    "CONTAINER_EXECUTION_MODE",
    "ExecutorRouter",
    "SCHEMA_VALID_BUT_EXECUTOR_UNAVAILABLE",
    "WEB_EXECUTION_MODE",
]