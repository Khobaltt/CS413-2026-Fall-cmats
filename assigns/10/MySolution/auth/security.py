from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest, digest as hmac_digest
import re
from secrets import token_bytes, token_urlsafe
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit

from itsdangerous import BadData, URLSafeTimedSerializer

from database.errors import ApiError

IDLE_SECONDS = 30 * 60
ABSOLUTE_SECONDS = 12 * 60 * 60
CSRF_SECONDS = 10 * 60
WINDOW = 60
SESSION_CAPACITY = 1024
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
ATTEMPT_LIMITS = {"register": (4, 16), "login": (5, 24), "password": (5, 16)}


def required():
    return ApiError(401, "authentication_required", "Sign in to continue.")


def digest(raw):
    return sha256(raw.encode("ascii")).hexdigest()


@dataclass
class Session:
    account_id: str
    created: float
    last_activity: float
    expires: float
    revoked: bool = False


class Security:
    def __init__(self, origin, clock=monotonic):
        parsed = urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.path or parsed.query or parsed.fragment or parsed.username is not None
                or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})):
            raise ValueError("Configure an exact HTTPS origin or a local HTTP loopback origin.")
        self.origin = origin
        self.host = parsed.netloc
        self.secure = parsed.scheme == "https"
        prefix = "__Host-" if self.secure else ""
        self.session_cookie = prefix + "lambda_session"
        self.csrf_cookie = prefix + "lambda_csrf"
        self.signer = URLSafeTimedSerializer(token_urlsafe(32), salt="lambda-csrf-v1")
        self.context_key = token_bytes(32)
        self.clock = clock
        self.sessions = {}
        self.attempts = {}
        self.lock = RLock()

    def lookup(self, raw, *, required_session=True):
        key = digest(raw) if raw and TOKEN.fullmatch(raw) else None
        session = self.sessions.get(key)
        now = self.clock()
        if (session is None or session.revoked or now >= session.expires
                or now - session.last_activity >= IDLE_SECONDS):
            if required_session:
                raise required()
            return None, None
        return key, session

    def prune_sessions(self):
        now = self.clock()
        for key, session in tuple(self.sessions.items()):
            if session.revoked or now >= session.expires or now - session.last_activity >= IDLE_SECONDS:
                del self.sessions[key]

    def ensure_session_space(self, replace=None):
        self.prune_sessions()
        if replace not in self.sessions and len(self.sessions) >= SESSION_CAPACITY:
            raise ApiError(503, "session_capacity", "Try signing in again later.")

    def rotate(self, account_id, *, replace=None, revoke_all=False):
        if replace in self.sessions:
            self.sessions[replace].revoked = True
        if revoke_all:
            for session in self.sessions.values():
                if session.account_id == account_id:
                    session.revoked = True
        self.prune_sessions()
        raw = token_urlsafe(32)
        now = self.clock()
        self.sessions[digest(raw)] = Session(account_id, now, now, now + ABSOLUTE_SECONDS)
        return raw

    def validate_origin(self, request, *, bootstrap=False):
        origin = request.headers.get("Origin")
        browser_bootstrap = (bootstrap and origin is None
                             and request.headers.get("Sec-Fetch-Site") == "same-origin")
        if (request.host != self.host or (origin != self.origin and not browser_bootstrap)
                or (bootstrap and request.headers.get("X-CSRF-Bootstrap") != "1")):
            raise ApiError(403, "invalid_origin", "The request origin could not be verified.")

    def csrf_context(self, session_key):
        if session_key is None:
            return None
        return hmac_digest(self.context_key, session_key.encode("ascii"), "sha256").hex()

    def token(self, context):
        return self.signer.dumps([self.csrf_context(context), token_urlsafe(24)])

    def token_valid(self, token, context):
        if not token or len(token) > 512:
            return False
        try:
            value = self.signer.loads(token, max_age=CSRF_SECONDS)
        except BadData:
            return False
        return isinstance(value, list) and len(value) == 2 and value[0] == self.csrf_context(context)

    def validate_csrf(self, request, key):
        self.validate_origin(request)
        self.validate_token_header(request, key)

    def validate_token_header(self, request, key):

        supplied = request.headers.get("X-CSRF-Token", "")
        cookie = request.cookies.get(self.csrf_cookie, "")
        if (not supplied or len(supplied) > 512 or not supplied.isascii()
                or not cookie.isascii() or not compare_digest(cookie, supplied)
                or not self.token_valid(cookie, key)):
            raise ApiError(403, "invalid_csrf", "Refresh the security token and try again.")

    def attempt(self, action, identity, network):
        now = self.clock()
        for key, (until, _) in tuple(self.attempts.items()):
            if until <= now:
                del self.attempts[key]
        keys = ((action, network, identity), (action, network))
        entries = [self.attempts.get(key, (now + WINDOW, 0)) for key in keys]
        for (until, count), limit in zip(entries, ATTEMPT_LIMITS[action]):
            if count >= limit:
                raise ApiError(429, "rate_limited", "Too many attempts. Try again in a minute.")
        if len(self.attempts) >= 4096:
            raise ApiError(429, "rate_limited", "Too many attempts. Try again in a minute.")
        for key, (until, count) in zip(keys, entries):
            self.attempts[key] = until, count + 1

    def set_cookie(self, response, name, value, seconds):
        response.set_cookie(name, value, max_age=seconds, path="/", httponly=True,
                            secure=self.secure, samesite="Lax")

    def response_token(self, response, token):
        self.set_cookie(response, self.csrf_cookie, token, CSRF_SECONDS)
        return response

    def clear(self, response):
        for name in (self.session_cookie, self.csrf_cookie):
            self.set_cookie(response, name, "", 0)
        return response
