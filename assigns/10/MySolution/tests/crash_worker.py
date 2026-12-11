from contextlib import contextmanager
import os
from pathlib import Path
import sys

from app import create_app
from database.storage import SQLiteStore
from support import Client

path, endpoint, side = sys.argv[1:]
app = create_app(Path(path))
app.test_client_class = Client
client = app.test_client()
assert client.login({"username": "student", "password": sys.stdin.read()}).status_code == 200
original = SQLiteStore.transaction


@contextmanager
def interrupt(self, *, write=True):
    with original(self, write=write):
        yield
        if side == "before":
            os._exit(70)
    if side == "after":
        os._exit(71)


SQLiteStore.transaction = interrupt
client.post(endpoint, headers={"If-Match": '"1"'}, json={
    "name": "Injected", "source": "42", "expected": {"kind": "value", "value": "42"},
})
raise RuntimeError("Fault injection did not reach the transaction.")
