from dataclasses import dataclass
from uuid import uuid4

from database.sqlite import transaction


@dataclass(frozen=True)
class Account:
    id: str
    username: str
    verifier: str

    def public(self):
        return {"id": self.id, "username": self.username}


class Accounts:
    def __init__(self, path):
        self.path = path

    def register(self, username, verifier):
        with transaction(self.path) as connection:
            connection.execute(
                """INSERT INTO accounts(id, username, verifier) VALUES (?, ?, ?)
                   ON CONFLICT(username) DO NOTHING""",
                (uuid4().hex, username, verifier),
            )

    def get(self, key, *, by_id=False):
        with transaction(self.path, write=False) as connection:
            query = ("SELECT * FROM accounts WHERE id=?" if by_id
                     else "SELECT * FROM accounts WHERE username=?")
            row = connection.execute(query, (key,)).fetchone()
        return Account(**row) if row is not None else None

    def update(self, account, verifier):
        with transaction(self.path) as connection:
            result = connection.execute(
                "UPDATE accounts SET verifier=? WHERE id=? AND verifier=?",
                (verifier, account.id, account.verifier),
            )
            return result.rowcount == 1
