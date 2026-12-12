"""CI only (RUN_POSTGRES_TESTS): after `alembic upgrade head` the real database is on the code's schema, so readiness passes."""
import os

import pytest


@pytest.mark.skipif(os.environ.get("RUN_POSTGRES_TESTS") != "1", reason="Isolated PostgreSQL opt-in")
def test_a_database_migrated_to_head_is_current():
    from app.core.db import engine
    from app.core.migrations import code_heads, database_revisions, schema_is_current
    with engine.connect() as connection:
        assert database_revisions(connection) == code_heads()
    assert schema_is_current() is True
