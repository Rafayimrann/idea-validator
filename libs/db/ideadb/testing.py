"""Pytest fixtures for tests that need Postgres + pgvector.

Set TEST_DATABASE_URL (e.g. postgresql+psycopg://idea:idea@localhost:5432/idea_test). Tests
marked `db` are skipped when it is not set. The schema is rebuilt from the Alembic migrations once
per session (which also tests the migrations) and all tables are truncated before each test.
"""

import os
from collections.abc import AsyncIterator, Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession

from ideadb import session as dbsession
from ideadb.models import Base


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    os.environ["DATABASE_URL"] = url
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    from ideadb.migrate import main as migrate

    migrate(["migrate", "head"])
    yield url


@pytest.fixture
async def db(database_url: str) -> AsyncIterator[AsyncSession]:
    """A clean database and a session on it."""
    await dbsession.dispose()
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with dbsession.get_engine().begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    async with dbsession.session_factory()() as s:
        yield s
    await dbsession.dispose()
