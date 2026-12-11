# ADD step 05: implement the account and session endpoints
from flask import Blueprint, jsonify, make_response, request

from database.errors import ApiError, invalid
from database.routes import read_body
from .passwords import HASHER, new_password, password_text, username_key
from .security import ABSOLUTE_SECONDS, required, digest

ACK = "If those details were eligible, the account is ready. Try signing in."


def credentials(*fields):
    payload = read_body()
    if not isinstance(payload, dict) or payload.keys() != set(fields):
        raise invalid("Send exactly these fields: " + ", ".join(fields) + ".")
    return tuple(payload[field] for field in fields)


def auth_routes(accounts, passwords, security):
    api = Blueprint("auth", __name__, url_prefix="/api/v1/auth")

    @api.before_request
    def reject_query():
        if request.args:
            raise invalid("This route does not accept query parameters.")

    def session(required_session=True):
        return security.lookup(request.cookies.get(security.session_cookie),
                               required_session=required_session)

    def signed_in(raw):
        token = security.token(digest(raw))
        response = jsonify(csrf_token=token)
        security.set_cookie(response, security.session_cookie, raw, ABSOLUTE_SECONDS)
        return security.response_token(response, token)

    @api.get("/csrf", provide_automatic_options=False)
    def csrf():
        security.validate_origin(request, bootstrap=True)
        with security.lock:
            key, _ = session(False)
            token = request.cookies.get(security.csrf_cookie)
            if not security.token_valid(token, key):
                token = security.token(key)
            return security.response_token(jsonify(csrf_token=token), token)

    @api.post("/register", provide_automatic_options=False)
    def register():
        with security.lock:
            key, _ = session(False)
            security.validate_csrf(request, key)
            raw_username, raw_password = credentials("username", "password")
            username = username_key(raw_username)
            security.attempt("register", username, request.remote_addr)
            if username is None:
                raise invalid("Use 3–32 ASCII letters, digits, underscores or hyphens, starting with a letter or digit.")
            password = new_password(raw_password, username)
            accounts.register(username, HASHER.hash(password))
        return jsonify(message=ACK), 202

    @api.post("/login", provide_automatic_options=False)
    def login():
        with security.lock:
            key, _ = session(False)
            security.validate_csrf(request, key)
            raw_username, raw_password = credentials("username", "password")
            username = username_key(raw_username)
            security.attempt("login", username, request.remote_addr)
            account = accounts.get(username) if username else None
            password = password_text(raw_password)
            if not passwords.verify(account.verifier if account else None, password):
                raise ApiError(401, "invalid_credentials", "Invalid username or password.")
            security.ensure_session_space(key)
            if HASHER.check_needs_rehash(account.verifier):
                if not accounts.update(account, HASHER.hash(password)):
                    raise required()
            return signed_in(security.rotate(account.id, replace=key))

    @api.get("/me", provide_automatic_options=False)
    def me():
        with security.lock:
            _, current = session()
            account = accounts.get(current.account_id, by_id=True)
            if account is None:
                raise required()
            current.last_activity = security.clock()
            return jsonify(account.public())

    @api.post("/logout", provide_automatic_options=False)
    def logout():
        with security.lock:
            key, current = session()
            security.validate_csrf(request, key)
            current.revoked = True
            security.prune_sessions()
        return security.clear(make_response("", 204))

    @api.put("/password", provide_automatic_options=False)
    def change_password():
        with security.lock:
            key, current = session()
            security.validate_csrf(request, key)
            old, new = credentials("current_password", "new_password")
            security.attempt("password", current.account_id, request.remote_addr)
            account = accounts.get(current.account_id, by_id=True)
            if account is None:
                raise required()
            if not passwords.verify(account.verifier, password_text(old)):
                raise ApiError(401, "invalid_credentials", "Invalid current password.")
            password = new_password(new, account.username)
            if not accounts.update(account, HASHER.hash(password)):
                raise required()
            return signed_in(security.rotate(account.id, replace=key, revoke_all=True))

    return api
