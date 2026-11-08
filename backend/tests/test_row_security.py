"""Row-level security on every table: on Supabase, the public anon key must read nothing."""

from uuid import uuid4

import pytest

from ebb.db.repo import PgStore
from ebb.db.saver import postgres_saver

pytestmark = pytest.mark.db

PROBE = "ebb_rls_probe"  # stands in for Supabase's anon and authenticated roles


def public_tables(conn) -> dict[str, bool]:
    """Each table in `public`, whoever owns it, and whether row-level security is on."""
    rows = conn.execute("select tablename, rowsecurity from pg_tables where schemaname = 'public'")
    return {row["tablename"]: row["rowsecurity"] for row in rows}


def test_migrating_alone_turns_row_security_on(pg_pool):
    """The CLI migrates without always building a checkpointer."""
    with pg_pool.connection() as conn:
        assert all(public_tables(conn).values())


def test_setting_up_the_saver_turns_row_security_on_for_every_table(pg_pool):
    # The fixture already migrated, so this also turns it on a second time, harmlessly.
    postgres_saver(PgStore(pg_pool))
    with pg_pool.connection() as conn:
        tables = public_tables(conn)
    assert all(tables.values())
    # Ebb's own tables and LangGraph's checkpoint tables are both covered.
    assert {"subjects", "document_chunks", "schema_migrations", "checkpoints"} <= tables.keys()


def test_another_role_reads_nothing_while_the_owner_reads_everything(pg_pool):
    postgres_saver(PgStore(pg_pool))
    with pg_pool.connection() as conn:
        conn.execute("insert into profiles (id) values (%s)", (uuid4(),))
        if not conn.execute("select 1 from pg_roles where rolname = %s", (PROBE,)).fetchone():
            conn.execute(f"create role {PROBE} nologin")
        try:
            # Supabase grants anon and authenticated every table in public; only RLS stops them.
            conn.execute(f"grant usage on schema public to {PROBE}")
            conn.execute(f"grant select on all tables in schema public to {PROBE}")
            with conn.transaction():
                conn.execute(f"set local role {PROBE}")
                seen = conn.execute("select count(*) as n from profiles").fetchone()["n"]
            assert seen == 0
            assert conn.execute("select count(*) as n from profiles").fetchone()["n"] == 1
        finally:
            conn.execute(f"drop owned by {PROBE}")
            conn.execute(f"drop role {PROBE}")
