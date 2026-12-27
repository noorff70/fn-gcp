# The one place that opens a MySQL (Cloud SQL) connection. Both MySQL repositories use it:
#
#   .env.dev or Cloud Run variables -> settings.py -> mysql_db.py -> mysql_*_repository.py
#
# It's only called when DB_BACKEND is "mysql". With "sqlite" this file isn't used to connect.
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

from fruit.config.settings import settings


# @contextmanager lets callers write `with mysql_cursor() as cur:`, like Java's
# try-with-resources. Code before `yield` runs on the way in, code after it on the way out.
@contextmanager
def mysql_cursor():
    """Open a connection, yield a cursor that returns rows as dicts, always close."""
    # The settings that are the same on your PC and in the cloud.
    kwargs = dict(
        user=settings.DB_USER,
        password=settings.DB_PASS,
        database=settings.DB_NAME,
        cursorclass=DictCursor,     # rows as dicts: r["fruit_name"] instead of r[1]
        connect_timeout=10,         # give up after 10 seconds instead of hanging
    )
    # The only difference between cloud and local is HOW to reach the database.
    if settings.INSTANCE_CONNECTION_NAME:
        # Cloud Run: --add-cloudsql-instances creates this Unix socket
        # A Unix socket is a special file, used here instead of an IP address and port. Example:
        # /cloudsql/fn-fruits:us-central1:<instance>. Google encrypts the traffic behind it,
        # and the service account needs roles/cloudsql.client.
        kwargs["unix_socket"] = f"/cloudsql/{settings.INSTANCE_CONNECTION_NAME}"
    else:
        # Your PC: normal host and port. Defaults to 127.0.0.1:3306, where a locally
        # running cloud-sql-proxy listens and forwards to Cloud SQL.
        kwargs["host"] = settings.DB_HOST
        kwargs["port"] = settings.DB_PORT

    # ** unpacks the dict into named arguments: connect(user=..., password=..., ...)
    # This opens a NEW connection per call. Fine here; a busy app would use a pool.
    conn = pymysql.connect(**kwargs)
    try:
        with conn.cursor() as cur:
            yield cur               # the caller's `with` block runs here
    finally:
        # Runs even if the query failed, so connections don't leak.
        # There's no conn.commit(), because the app only reads. An INSERT would need one.
        conn.close()
