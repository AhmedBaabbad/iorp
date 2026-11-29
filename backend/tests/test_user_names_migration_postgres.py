"""RUN_POSTGRES_TESTS: reversible bilingual user migration in an isolated PostgreSQL schema."""
import importlib.util
import os
from pathlib import Path
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from tests.test_production_allocation_postgres import pg

pytestmark=pytest.mark.skipif(os.environ.get('RUN_POSTGRES_TESTS')!='1',reason='Requires isolated PostgreSQL')


def test_existing_user_name_upgrade_downgrade_and_rerun(pg):
    engine, ids = pg
    path=Path(__file__).parents[1]/'alembic/versions/f6a1b2q0_bilingual_user_names.py'
    spec=importlib.util.spec_from_file_location('user_names_migration', path)
    migration=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision=='f6a1b2p9'
    with engine.begin() as conn:
        conn.execute(sa.text('ALTER TABLE foundation_users DROP COLUMN full_name_en'))
        before=conn.execute(sa.text('SELECT full_name FROM foundation_users WHERE id=:id'),{'id':ids['user']}).scalar_one()
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            assert conn.execute(sa.text('SELECT full_name, full_name_en FROM foundation_users WHERE id=:id'),{'id':ids['user']}).one()==(before,None)
            conn.execute(sa.text('UPDATE foundation_users SET full_name_en=:name WHERE id=:id'),{'name':'English name','id':ids['user']})
            migration.downgrade()
            assert conn.execute(sa.text('SELECT full_name FROM foundation_users WHERE id=:id'),{'id':ids['user']}).scalar_one()==before
            assert 'full_name_en' not in {c['name'] for c in sa.inspect(conn).get_columns('foundation_users')}
            migration.upgrade()
            assert conn.execute(sa.text('SELECT full_name_en FROM foundation_users WHERE id=:id'),{'id':ids['user']}).scalar_one() is None
