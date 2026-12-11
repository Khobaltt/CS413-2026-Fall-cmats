from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3

APPLICATION_ID = 0x4C533130
SCHEMA_VERSION = 1

SCHEMA = (
    """CREATE TABLE accounts (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        verifier TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE records (
        sequence INTEGER PRIMARY KEY,
        owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('program', 'collection')),
        id TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        document TEXT NOT NULL CHECK (json_valid(document)),
        UNIQUE (owner, kind, name)
    ) STRICT""",
    "CREATE INDEX records_owner_order ON records(owner, kind, sequence)",
)


def connect(path, *, readonly=False):
    uri = Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    connection = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA synchronous=FULL")
    except BaseException:
        connection.close()
        raise
    return connection


@contextmanager
def transaction(path, *, write=True):
    with closing(connect(path)) as connection:
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def reserve_file(path):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)


def identity(connection):
    return (connection.execute("PRAGMA application_id").fetchone()[0],
            connection.execute("PRAGMA user_version").fetchone()[0])


def initialize(path):
    path = Path(path).resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        reserve_file(path)
    except FileExistsError:
        pass
    with transaction(path) as connection:
        version = identity(connection)
        if version == (0, 0) and not connection.execute(
            "SELECT 1 FROM sqlite_schema LIMIT 1"
        ).fetchone():
            for statement in SCHEMA:
                connection.execute(statement)
            connection.execute(f"PRAGMA application_id={APPLICATION_ID}")
            connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        elif version != (APPLICATION_ID, SCHEMA_VERSION):
            raise RuntimeError("Unsupported database schema.")
    with closing(connect(path)) as connection:
        if connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise RuntimeError("SQLite WAL mode is unavailable.")
    return path
