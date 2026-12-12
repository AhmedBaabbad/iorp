"""Is the database on the schema this code was written for?

The code's Alembic heads are read once from the migration scripts shipped in the image; the database's revision is read
from `alembic_version`. Readiness is refused while they differ, so a new image never serves a database whose migrations
were not run (or an older image a database migrated past it). The two revisions are logged, never returned to callers.
"""
import logging
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)
BACKEND_ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def code_heads() -> frozenset[str]:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    return frozenset(ScriptDirectory.from_config(config).get_heads())


def database_revisions(connection) -> frozenset[str]:
    from alembic.runtime.migration import MigrationContext
    return frozenset(MigrationContext.configure(connection).get_current_heads())


def schema_is_current() -> bool:
    from app.core.db import engine
    with engine.connect() as connection:
        current = database_revisions(connection)
    expected = code_heads()
    if current != expected:
        log.warning("Database schema is not current: database at %s, code expects %s. Run the migrate step.",
                    sorted(current) or "nothing", sorted(expected))
        return False
    return True
