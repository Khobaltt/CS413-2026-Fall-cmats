import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from database.sqlite import APPLICATION_ID, SCHEMA_VERSION, connect, identity, reserve_file


def validate(connection):
    if identity(connection) != (APPLICATION_ID, SCHEMA_VERSION):
        raise ValueError("Database is not a supported LAMBDA-studio database.")
    if [row[0] for row in connection.execute("PRAGMA integrity_check")] != ["ok"]:
        raise ValueError("SQLite integrity check failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite foreign key check failed.")
    for table in ("accounts", "records"):
        connection.execute(f"SELECT * FROM {table} LIMIT 0")


def check(path):
    with closing(connect(path, readonly=True)) as connection:
        validate(connection)


def backup(live, output):
    live, output = Path(live).resolve(), Path(output).resolve()
    if output in {live, Path(str(live) + "-wal"), Path(str(live) + "-shm")}:
        raise ValueError("Use a separate backup file.")
    reserve_file(output)
    try:
        with closing(connect(live, readonly=True)) as source, closing(connect(output)) as target:
            if identity(source) != (APPLICATION_ID, SCHEMA_VERSION):
                raise ValueError("Database is not a supported LAMBDA-studio database.")
            source.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
            validate(target)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def restore(backup_path, live):
    source, target = Path(backup_path).resolve(), Path(live).resolve()
    if target in {source, Path(str(source) + "-wal"), Path(str(source) + "-shm")}:
        raise ValueError("Use distinct source and destination files.")
    with closing(connect(source, readonly=True)) as saved:
        # Hold the validated read snapshot through the backup copy.
        saved.execute("BEGIN")
        validate(saved)
        if not target.exists():
            reserve_file(target)
        with closing(connect(target)) as destination:
            if identity(destination) not in ((0, 0), (APPLICATION_ID, SCHEMA_VERSION)):
                raise ValueError("Destination has an unsupported database schema.")
            if identity(destination) == (0, 0) and destination.execute(
                "SELECT 1 FROM sqlite_schema LIMIT 1"
            ).fetchone():
                raise ValueError("Destination contains an unrelated database.")
            saved.backup(destination)
            validate(destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else
                                     "SQLite backup and recovery")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check").add_argument("database")
    save = commands.add_parser("backup")
    save.add_argument("database")
    save.add_argument("output")
    recover = commands.add_parser("restore")
    recover.add_argument("backup")
    recover.add_argument("database")
    recover.add_argument("--offline", action="store_true", required=True,
                         help="confirm the application is stopped")
    args = parser.parse_args()
    try:
        if args.command == "check":
            check(args.database)
        elif args.command == "backup":
            backup(args.database, args.output)
        else:
            restore(args.backup, args.database)
    except (ValueError, OSError, sqlite3.Error):
        parser.exit(1, "Recovery operation failed. Check paths, permissions, and database integrity.\n")
    print(f"{args.command}: ok")


if __name__ == "__main__":
    main()
