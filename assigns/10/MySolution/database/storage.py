from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from threading import RLock
from time import monotonic
from uuid import uuid4

from .errors import ApiError, invalid
from .sqlite import transaction

MAX_SNAPSHOTS = 64
MAX_GLOBAL_SNAPSHOTS = 256
SNAPSHOT_SECONDS = 600


@dataclass
class Snapshot:
    records: tuple
    expires: float
    tokens_by_offset: dict[int, str] = field(default_factory=dict)


class Pagination:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = RLock()
        self.snapshots = {}
        self.cursors = {}

    def page(self, store, kind, limit, cursor):
        owner = store.owner
        with self.lock:
            now = self.clock()
            for key, snapshot in tuple(self.snapshots.items()):
                if snapshot.expires <= now:
                    del self.snapshots[key]
                    for token in snapshot.tokens_by_offset.values():
                        del self.cursors[token]
            if cursor is None:
                records = store.records(kind)
                if len(records) <= limit:
                    return {"items": list(records), "next_cursor": None}
                key = owner, kind, tuple((record["id"], record["revision"]) for record in records)
                snapshot = self.snapshots.get(key)
                if snapshot is None:
                    if (sum(saved_owner == owner for saved_owner, *_ in self.snapshots) >= MAX_SNAPSHOTS
                            or len(self.snapshots) >= MAX_GLOBAL_SNAPSHOTS):
                        raise ApiError(409, "capacity_limit", "Pagination snapshot capacity reached.")
                    snapshot = self.snapshots[key] = Snapshot(records, now + SNAPSHOT_SECONDS)
                offset = 0
            else:
                saved = self.cursors.get(cursor)
                if saved is None or saved[:2] != (owner, kind):
                    raise invalid("Invalid cursor for this resource.")
                _, _, snapshot, offset = saved

            stop = offset + limit
            token = None
            if stop < len(snapshot.records):
                token = snapshot.tokens_by_offset.get(stop)
                if token is None:
                    token = snapshot.tokens_by_offset[stop] = uuid4().hex
                    self.cursors[token] = (owner, kind, snapshot, stop)
            return {"items": list(snapshot.records[offset:stop]), "next_cursor": token}
class SQLiteStore:
    def __init__(self, path, owner, pagination):
        self.path = path
        self.owner = owner
        self.pagination = pagination
        self.connection = None

    @contextmanager
    def transaction(self, *, write=True):
        with transaction(self.path, write=write) as connection:
            self.connection = connection
            try:
                yield
            finally:
                self.connection = None

    def get(self, kind, record_id):
        row = self.connection.execute(
            "SELECT document FROM records WHERE owner=? AND kind=? AND id=?",
            (self.owner, kind, record_id),
        ).fetchone()
        return json.loads(row["document"]) if row is not None else None

    def records(self, kind):
        rows = self.connection.execute(
            "SELECT document FROM records WHERE owner=? AND kind=? ORDER BY sequence",
            (self.owner, kind),
        )
        return tuple(json.loads(row["document"]) for row in rows)

    def put(self, kind, record):
        result = self.connection.execute(
            """INSERT INTO records(owner, kind, id, name, document) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, document=excluded.document
               WHERE records.owner=excluded.owner AND records.kind=excluded.kind""",
            (self.owner, kind, record["id"], record["name"], json.dumps(record)),
        )
        if result.rowcount != 1:
            raise RuntimeError("Unexpected record write count.")

    def delete(self, kind, record_id):
        self.connection.execute("DELETE FROM records WHERE owner=? AND kind=? AND id=?",
                                (self.owner, kind, record_id))

    def page(self, kind, limit, cursor):
        return self.pagination.page(self, kind, limit, cursor)
