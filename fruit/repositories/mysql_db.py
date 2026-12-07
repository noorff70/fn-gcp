from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from fruit.config.settings import settings


@contextmanager
def mysql_cursor():
    """Open a connection, yield a cursor that returns rows as dicts, always close."""
    kwargs = dict(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        database=settings.DB_NAME,
        cursorclass=DictCursor,
        connect_timeout=10,
    )
    if settings.INSTANCE_CONNECTION_NAME:
        # Cloud Run: --add-cloudsql-instances creates this Unix socket
        kwargs["unix_socket"] = f"/cloudsql/{settings.INSTANCE_CONNECTION_NAME}"
    else:
        kwargs["host"] = settings.DB_HOST
        kwargs["port"] = settings.DB_PORT

    conn = pymysql.connect(**kwargs)
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()