"""Apply migrations: `python -m ideadb.migrate` (run by the k8s `migrate` Job and in compose).

Alembic runs synchronously with psycopg 3, using the same DATABASE_URL as the services.
"""

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

from ideadb.session import database_url

HERE = Path(__file__).resolve().parent


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    cfg.set_main_option("sqlalchemy.url", database_url())
    return cfg


def main(argv: list[str]) -> int:
    target = argv[1] if len(argv) > 1 else "head"
    if target.startswith("-"):
        command.downgrade(alembic_config(), target[1:] or "-1")
    else:
        command.upgrade(alembic_config(), target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
