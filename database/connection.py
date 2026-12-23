import psycopg

from config.settings import settings


def connect_owner() -> psycopg.Connection:
    return psycopg.connect(settings.database_url)


def connect_readonly() -> psycopg.Connection:
    return psycopg.connect(settings.readonly_database_url)
