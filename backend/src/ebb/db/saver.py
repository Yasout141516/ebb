"""The Postgres checkpointer, shared by the CLI and the API."""

from langgraph.checkpoint.postgres import PostgresSaver

from ebb.db.migrate import enable_row_security, migration_lock
from ebb.db.repo import PgStore


def postgres_saver(store: PgStore) -> PostgresSaver:
    saver = PostgresSaver(store.pool)
    # setup() creates or upgrades its own tables; two first runs at once must not race.
    with migration_lock(store.pool):
        saver.setup()
        # Every table now exists, LangGraph's included: close them to Supabase's Data API.
        with store.pool.connection() as conn:
            enable_row_security(conn)
    return saver
