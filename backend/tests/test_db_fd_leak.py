"""`with core.db() as c:` must close the connection, not only commit.

The live server ran out of file descriptors because sqlite3's own context manager only
commits or rolls back; every request left hub.db and hub.db-wal open (2026-12-14).
"""
import sqlite3

import pytest

from hub import core


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DB_PATH", tmp_path / "hub.db")
    core._INITIALIZED_DBS.discard(str(tmp_path / "hub.db"))
    return tmp_path / "hub.db"


def test_with_block_closes_connection(tmp_db):
    with core.db() as c:
        c.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        c.execute("SELECT 1")


def test_with_block_still_commits(tmp_db):
    with core.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS t(x)")
        c.execute("INSERT INTO t VALUES (1)")
    with core.db() as c:
        assert c.execute("SELECT count(*) FROM t").fetchone()[0] == 1


def test_with_block_rolls_back_on_error(tmp_db):
    with core.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS t(x)")
    with pytest.raises(RuntimeError):
        with core.db() as c:
            c.execute("INSERT INTO t VALUES (1)")
            raise RuntimeError("boom")
    with core.db() as c:
        assert c.execute("SELECT count(*) FROM t").fetchone()[0] == 0
