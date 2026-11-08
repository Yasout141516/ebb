"""Apply db/migrations/*.sql in filename order, once each."""

from contextlib import AbstractContextManager
from importlib.resources import files

from psycopg import Connection
from psycopg_pool import ConnectionPool

from ebb.db.locks import advisory_lock

MIGRATION_LOCK = 7_231_001  # arbitrary advisory-lock key


def migration_lock(pool: ConnectionPool) -> AbstractContextManager[bool]:
    """MIGRATION_LOCK held at session level, for schema work that cannot run inside a
    transaction (LangGraph's checkpointer setup uses CREATE INDEX CONCURRENTLY)."""
    return advisory_lock(pool, MIGRATION_LOCK, wait=True)


def enable_row_security(conn: Connection) -> None:
    """Turn row-level security on for every table Ebb owns in `public`, with no policies.

    On Supabase, the public anon key (in every visitor's browser) can query `public` tables
    through the Data API unless RLS stops it. Ebb's backend connects as the tables' owner,
    which RLS does not apply to, so the backend is unaffected (decision E1: the backend
    filters by user; RLS is the backstop). `migrate` runs it, and so does the checkpointer's
    setup, after LangGraph has made its own tables."""
    conn.execute(
        """
        do $$
        declare t record;
        begin
          for t in select tablename from pg_tables
                   where schemaname = 'public' and tableowner = current_user and not rowsecurity
          loop
            execute format('alter table public.%I enable row level security', t.tablename);
          end loop;
        end $$
        """,
        prepare=False,
    )


def migrate(conn: Connection, until: str | None = None) -> list[str]:
    """Apply pending migrations (up to file name `until`, if given); return the names applied.

    Safe to run concurrently.
    """
    folder = files("ebb.db").joinpath("migrations")
    scripts = sorted(
        (entry for entry in folder.iterdir() if entry.name.endswith(".sql")),
        key=lambda entry: entry.name,
    )
    applied: list[str] = []
    with conn.transaction():
        conn.execute("select pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        conn.execute(
            "create table if not exists schema_migrations ("
            " version text primary key,"
            " applied_at timestamptz not null default now())"
        )
        done = {row["version"] for row in conn.execute("select version from schema_migrations")}
        for script in scripts:
            if script.name in done:
                continue
            if until is not None and script.name > until:
                break
            # A script holds many statements, which a prepared statement cannot; the pool
            # prepares everything (prepare_threshold 0), so opt out here.
            conn.execute(script.read_text(encoding="utf-8"), prepare=False)
            conn.execute("insert into schema_migrations (version) values (%s)", (script.name,))
            applied.append(script.name)
        # A migration's new table is closed at once, whichever process ran it.
        enable_row_security(conn)
    return applied
