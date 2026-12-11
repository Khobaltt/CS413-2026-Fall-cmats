import os
import logging
from time import monotonic

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from Assign07.app import rpc_routes
from auth.accounts import Accounts
from auth.passwords import Passwords
from auth.routes import auth_routes
from auth.security import Security
from database.errors import ApiError
from database.routes import routes
from database.service import Database
from database.sqlite import initialize
from database.storage import Pagination, SQLiteStore
from database.validation import MAX_BODY_BYTES
from studio_server import studio_routes

HTTP_CODES = {
    400: ("invalid_request", "The request is invalid."),
    404: ("record_not_found", "The route does not exist."),
    405: ("method_not_allowed", "The route does not support this method."),
    413: ("request_too_large", "The request body is too large."),
    415: ("unsupported_media_type", "The media type is unsupported."),
    500: ("internal_error", "An unexpected error occurred."),
}
def create_app(db_path=None, *, origin=None, clock=monotonic):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    path = initialize(db_path or os.environ.get("LAMBDA_DB", "instance/library.sqlite3"))
    security = Security(origin or os.environ.get("LAMBDA_ORIGIN", "http://127.0.0.1:9000"), clock)
    pagination = Pagination(clock)

    @app.before_request
    def validate_host():
        if request.host != security.host:
            raise ApiError(400, "invalid_host", "Use the configured application host.")

    def database_for(owner):
        return Database(SQLiteStore(path, owner, pagination))

    app.register_blueprint(auth_routes(Accounts(path), Passwords(), security))
    app.register_blueprint(routes(database_for, security))
    app.register_blueprint(studio_routes())
    app.register_blueprint(rpc_routes())
    @app.after_request
    def response_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.errorhandler(ApiError)
    def api_error(error):
        return jsonify(error.body), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        status = error.code
        code, message = HTTP_CODES.get(status, ("invalid_request", "The request could not be handled."))
        response = jsonify({"error": {"code": code, "message": message}})
        response.status_code = status
        if status == 405 and error.valid_methods:
            response.headers["Allow"] = ", ".join(sorted(error.valid_methods))
        return response

    @app.errorhandler(Exception)
    def unexpected_error(_error):
        app.logger.error("Unhandled application error.")
        return jsonify(error={"code": "internal_error", "message": "An unexpected error occurred."}), 500

    return app


if __name__ == "__main__":
    logging.getLogger("werkzeug").disabled = True
    create_app().run(host="127.0.0.1", port=9000, debug=False, use_reloader=False)
