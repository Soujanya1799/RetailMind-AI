"""Shared fixtures — decompress packaged DB once per session."""

from __future__ import annotations

import pytest

from retailmind.db.connection import ensure_database, get_connection


@pytest.fixture(scope="session")
def db_path():
    return ensure_database()


@pytest.fixture
def conn(db_path):
    connection = get_connection(db_path)
    try:
        yield connection
    finally:
        connection.close()
