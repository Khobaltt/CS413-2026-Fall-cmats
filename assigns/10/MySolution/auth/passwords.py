from secrets import token_urlsafe
import re
from unicodedata import category, normalize

from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import VerificationError, InvalidHashError

from database.errors import invalid

USERNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,31}")
BLOCKED = frozenset({
    "123456789012345", "1234567890123456", "passwordpassword",
    "password12345678", "qwertyuiopasdfgh", "letmeinletmeinletmein",
    "correct horse battery staple", "lambda-studio123", "lambdastudio123",
    "lambdastudio2026", "bostonuniversity",
})
HASHER = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1, type=Type.ID)


def username_key(value):
    value = value.strip() if isinstance(value, str) else ""
    return value.lower() if USERNAME.fullmatch(value) else None


def password_text(value):
    if not isinstance(value, str) or not 15 <= len(value) <= 256:
        return None
    value = normalize("NFC", value)
    if not 15 <= len(value) <= 256 or any(category(char) in ("Cc", "Cs") for char in value):
        return None
    return value


def new_password(value, username):
    password = password_text(value)
    if password is None:
        raise invalid("Use a password of 15–256 Unicode characters without control characters.")
    if password.casefold() in BLOCKED | {username, username + "123", username + "2026"}:
        raise invalid("Choose a less common password, such as a unique passphrase or a generated password.")
    return password


class Passwords:
    def __init__(self):
        self.dummy = HASHER.hash(token_urlsafe(32))

    def verify(self, verifier, password):
        try:
            params = extract_parameters(verifier) if verifier else None
        except (InvalidHashError, ValueError, TypeError):
            params = None
        supported = (params is not None and params.type == Type.ID and params.version == 19
                     and 8 * params.parallelism <= params.memory_cost <= 65_536
                     and 1 <= params.time_cost <= 5 and 1 <= params.parallelism <= 4
                     and 8 <= params.salt_len <= 64 and 16 <= params.hash_len <= 64)
        try:
            verified = HASHER.verify(verifier if supported else self.dummy, password or "")
        except (VerificationError, InvalidHashError):
            return False
        return bool(supported and password is not None and verified)
