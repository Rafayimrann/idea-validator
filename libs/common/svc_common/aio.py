"""Run a coroutine from a command-line entry point.

On Windows, asyncio's default event loop (Proactor) cannot run psycopg in async mode, so every CLI
that touches Postgres from the host (dataset builder, drift, analyst build, retrieval index) would
fail there. This uses the selector loop on Windows and the normal loop everywhere else.
"""

import asyncio
import selectors
import sys
from collections.abc import Coroutine
from typing import Any


def run[T](coro: Coroutine[Any, Any, T]) -> T:
    if sys.platform == "win32":
        return asyncio.run(coro, loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    return asyncio.run(coro)
