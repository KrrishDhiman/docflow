"""Initialize LangGraph PostgresSaver checkpoint tables and grant runtime permissions."""

import os

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql

from docflow.core.config import get_settings


def setup_checkpoints(db_url: str | None = None, app_user: str | None = None) -> None:
    """Create LangGraph checkpoint tables and grant DML privileges to the app role."""
    settings = get_settings()
    conn_str = db_url or settings.checkpoint_database_url
    if conn_str.startswith("postgresql+psycopg://"):
        conn_str = conn_str.replace("postgresql+psycopg://", "postgresql://", 1)

    with PostgresSaver.from_conn_string(conn_str) as checkpointer:
        checkpointer.setup()

    role_name = app_user or os.getenv("DOCFLOW_APP_USER", "docflow_app")
    if role_name:
        with psycopg.connect(conn_str, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role_name,))
                if cur.fetchone() is not None:
                    ident = sql.Identifier(role_name)
                    cur.execute(
                        sql.SQL(
                            "GRANT SELECT, INSERT, UPDATE, DELETE "
                            "ON ALL TABLES IN SCHEMA public TO {}"
                        ).format(ident)
                    )
                    cur.execute(
                        sql.SQL(
                            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}"
                        ).format(ident)
                    )


if __name__ == "__main__":
    setup_checkpoints()
