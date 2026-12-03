"""Root conftest: shared fixtures for every test suite in the monorepo."""

import asyncio
import sys

# On Windows, Python's default event loop (Proactor) cannot run psycopg's async mode.
# Use the selector loop there; Linux and Mac (and CI, Docker, Kubernetes) already use it.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

pytest_plugins = ["ideadb.testing"]
