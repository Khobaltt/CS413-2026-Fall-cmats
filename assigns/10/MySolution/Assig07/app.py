"""Public LAMBDA3 JSON-RPC blueprint, independent of the library."""
import json
from flask import Blueprint, Flask, jsonify, request
from .dispatcher import dispatch
from .errors import RpcError
from .service import LambdaService

def reject_constant(value):
    raise ValueError("Non-JSON numeric constant")
def rpc_routes(service=None):
    app = Blueprint("lambda_rpc", __name__)
    adapter = service if service is not None else LambdaService()

    @app.post("/rpc", provide_automatic_options=False)
    def rpc():
        if request.mimetype != "application/json":
            return jsonify({"error": "Content-Type must be application/json"}), 415
        request.max_content_length = 1_048_576
        raw = request.get_data()
        try:
            # Strict UTF-8 and constants; Python's default accepts NaN/Infinity.
            payload = json.loads(raw.decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, UnicodeError, RecursionError):
            return jsonify(RpcError(-32700, "Parse error").response(None)), 200
        response = dispatch(payload, adapter)
        if response is None:
            return "", 204
        return jsonify(response), 200

    return app

def create_app(service=None):
    app = Flask(__name__)
    app.register_blueprint(rpc_routes(service))
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8000, debug=False)
