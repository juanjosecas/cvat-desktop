# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

from contextlib import contextmanager, nullcontext

from django.db import connection, transaction

__all__ = ("transaction_with_repeatable_read",)


@contextmanager
def _deferred_sqlite_transactions():
    """
    Let SQLite transactions started in this context only read-lock the database,
    regardless of the configured transaction mode. They must not write.
    """
    # The mode is initialized when the connection is established
    connection.ensure_connection()
    # transaction_mode is not documented as a connection attribute, only as a database option.
    # There is no public way to change it for one transaction.
    configured_mode = connection.transaction_mode
    connection.transaction_mode = "DEFERRED"
    try:
        yield
    finally:
        connection.transaction_mode = configured_mode


@contextmanager
def transaction_with_repeatable_read():
    """
    Run read-only queries on one snapshot of the database.
    With SQLite, other connections can only write at the same time in the WAL journal mode.
    """
    is_sqlite = connection.vendor == "sqlite"
    with _deferred_sqlite_transactions() if is_sqlite else nullcontext(), transaction.atomic():
        match connection.vendor:
            case "postgresql":
                connection.cursor().execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ;")
                connection.cursor().execute("SET TRANSACTION READ ONLY;")
            case "sqlite":
                pass
            case _:
                raise NotImplementedError(
                    "transaction_with_repeatable_read is not implemented "
                    f"for {connection.vendor} backend"
                )
        yield
