import psycopg

from config.settings import settings


def connect_owner() -> psycopg.Connection:
    """Full access. For schema setup and data loading only."""
    return psycopg.connect(settings.database_url)


def connect_readonly() -> psycopg.Connection:
    """SELECT-only access. Everything driven by an LLM must use this."""
    return psycopg.connect(settings.readonly_database_url)
