"""Parameter validation, supplied LAMBDA3 adapter, and terminable interpretation."""
import json
import logging
import multiprocessing as mp
from pathlib import Path
import time
from threading import BoundedSemaphore
from tempfile import TemporaryDirectory
from .errors import RpcError

MAX_SOURCE_BYTES = 16_384
INTERPRET_SECONDS = 2.0
LOGGER = logging.getLogger(__name__)
EXECUTION_SLOTS = BoundedSemaphore(2)
def load_backend():
    from .LAMBDA3 import lambda3
    return lambda3

def parse_checked(backend, source):
    try:
        expression, typ = backend.d0exp_parse_and_typecheck(source)
        return expression, backend.format_type(typ)
    except backend.LambdaSyntaxError as exc:
        # Use the parser's short message, never SyntaxError's filename rendering.
        data = {"kind": "syntax", "detail": exc.msg}
        if exc.lineno is not None:
            data["line"] = exc.lineno
        if exc.offset is not None:
            data["column"] = exc.offset
        raise RpcError(-32010, "LAMBDA syntax error", data) from None
    except backend.TypeCheckError as exc:
        raise RpcError(-32011, "LAMBDA type error",
                       {"kind": "type", "detail": str(exc)}) from None

def execution_worker(result_path, method, source, target):
    """Spawn entry point: ASTs and closures remain inside the child process."""
    try:
        backend = load_backend()
        expression, typ = parse_checked(backend, source)
        if method == "lambda.interpret":
            value = backend.d0exp_evaluate(expression)
            result = {"type": typ, "value": backend.d0val_format(value)}
        elif method == "lambda.typecheck":
            result = {"type": typ}
        else:
            compiler = backend.d0exp_compile if target == "python" else backend.d0exp_compile_js
            result = {"target": target, "code": compiler(expression)}
        outcome = ("result", result)
    except RpcError as exc:
        outcome = ("error", (exc.code, exc.message, exc.data))
    except Exception:
        LOGGER.error("LAMBDA execution failed.")
        outcome = ("error", (-32603, "Internal error", None))
    # A file avoids blocking on a full IPC pipe for large formatted values
    encoded = json.dumps(outcome)
    if len(encoded) > 262_144:
        encoded = json.dumps(("error", (-32013, "Result too large", {"kind": "output_limit"})))
    with open(result_path, "w", encoding="utf-8") as destination:
        destination.write(encoded)
def run_source(method, source, target, seconds):
    """Bound startup, parsing, evaluation, formatting and result writing."""
    context = mp.get_context("spawn")
    with TemporaryDirectory(prefix="lambda-rpc-") as directory:
        result_path = str(Path(directory) / "result.json")
        process = context.Process(target=execution_worker, args=(result_path, method, source, target), daemon=True)
        deadline = time.monotonic() + seconds
        try:
            process.start()
            process.join(timeout=max(0, deadline - time.monotonic()))
            if process.is_alive() or time.monotonic() > deadline:
                raise RpcError(-32012, "Execution timeout",
                               {"kind": "timeout", "limit_seconds": seconds})
            if process.exitcode != 0 or not Path(result_path).is_file():
                LOGGER.error("Interpretation worker exited without a result")
                raise RpcError(-32603, "Internal error")
            with open(result_path, encoding="utf-8") as result_file:
                kind, payload = json.load(result_file)
            if kind == "error":
                raise RpcError(*payload)
            return payload
        finally:
            # No child may continue computing after a response/deadline expiry.
            if process.pid is not None:
                if process.is_alive():
                    process.terminate()
                process.join(timeout=0.2)
                if process.is_alive():
                    process.kill()
                    process.join()
                process.close()

class LambdaService:
    def __init__(self, seconds=INTERPRET_SECONDS):
        self.seconds = seconds

    def call(self, method, params):
        names = {"service.health", "lambda.typecheck", "lambda.interpret", "lambda.compile"}
        if method not in names:
            raise RpcError(-32601, "Method not found")
        expected = ({"source", "target"} if method == "lambda.compile" else
                    set() if method == "service.health" else {"source"})
        if not isinstance(params, dict) or set(params) != expected:
            raise RpcError(-32602, "Invalid params", {"expected_keys": sorted(expected)})
        if method == "service.health":
            return {"status": "ok", "version": "1.0"}
        source = params["source"]
        if not isinstance(source, str) or not source.strip():
            raise RpcError(-32602, "Invalid params", {"field": "source", "reason": "nonempty string required"})
        try:
            size = len(source.encode("utf-8"))
        except UnicodeEncodeError:
            raise RpcError(-32602, "Invalid params", {"field": "source", "reason": "invalid Unicode"}) from None
        if size > MAX_SOURCE_BYTES:
            raise RpcError(-32602, "Invalid params", {"field": "source", "max_bytes": MAX_SOURCE_BYTES})
        if method == "lambda.compile" and params["target"] not in ("python", "javascript"):
            raise RpcError(-32602, "Invalid params", {"field": "target", "allowed": ["python", "javascript"]})
        if not EXECUTION_SLOTS.acquire(blocking=False):
            raise RpcError(-32014, "Execution capacity reached", {"kind": "busy"})
        try:
            return run_source(method, source, params.get("target"), self.seconds)
        finally:
            EXECUTION_SLOTS.release()
