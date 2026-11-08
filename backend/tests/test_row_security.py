"""Row-level security on every table: on Supabase, the public anon key must read nothing."""

from uuid import uuid4

import pytest

from ebb.db.repo import PgStore
from ebb.db.saver import postgres_saver

pytestmark = pytest.mark.db

PROBE = "ebb_rls_probe"  # stands in for Supabase's anon and authenticated roles


def tables_without_row_security(conn) -> list[str]:
    rows = conn.execute(
        "select tablename from pg_tables where schemaname = 'public' and not rowsecurity"
    ).fetchall()
    return sorted(row["tablename"] for row in rows)


def test_migrating_alone_turns_row_security_on(pg_pool):
    """The CLI migrates without always building a checkpointer."""
    with pg_pool.connection() as conn:
        assert tables_without_row_security(conn) == []


def test_setting_up_the_saver_turns_row_security_on_for_every_table(pg_pool):
    postgres_saver(PgStore(pg_pool))
    with pg_pool.connection() as conn:
        assert tables_without_row_security(conn) == []
        names = {
            row["tablename"]
            for row in conn.execute("select tablename from pg_tables where schemaname = 'public'")
        }
    # Ebb's own tables and LangGraph's checkpoint tables are both covered.
    assert {"subjects", "document_chunks", "schema_migrations", "checkpoints"} <= names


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


def test_turning_row_security_on_twice_is_harmless(pg_pool):
    store = PgStore(pg_pool)
    postgres_saver(store)
    postgres_saver(store)
    with pg_pool.connection() as conn:
        assert tables_without_row_security(conn) == []
