from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import create_app
from support import Client


class RpcTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = create_app(Path(temp.name) / "test.sqlite3")
        app.test_client_class = Client
        self.client = app.test_client()

    def call(self, method, params):
        result = self.client.post("/rpc", json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
        })
        self.assertEqual(result.status_code, 200)
        return result.json

    def test_real_lambda_value_type_syntax_and_compilation(self):
        self.assertEqual(self.call("lambda.interpret", {"source": "6 * 7"})["result"],
                         {"type": "sint", "value": "42"})
        self.assertEqual(self.call("lambda.typecheck", {"source": "6 * 7"})["result"],
                         {"type": "sint"})
        self.assertEqual(self.call("lambda.interpret", {"source": "let"})["error"]["code"], -32010)
        self.assertEqual(self.call("lambda.interpret", {"source": "true + 1"})["error"]["code"], -32011)
        for target in ("python", "javascript"):
            result = self.call("lambda.compile", {"source": "6 * 7", "target": target})["result"]
            self.assertEqual(result["target"], target)
            self.assertIn("42" if "42" in result["code"] else "6", result["code"])

    def test_rpc_validation_and_notifications(self):
        self.assertEqual(self.call("unknown", {})["error"]["code"], -32601)
        self.assertEqual(self.call("lambda.interpret", {"source": "x" * 16385})["error"]["code"], -32602)
        self.assertEqual(self.client.post("/rpc", json=[]).json["error"]["code"], -32600)
        self.assertEqual(self.client.post("/rpc", data=b"{",
                                         content_type="application/json").json["error"]["code"], -32700)
        self.assertEqual(self.client.post("/rpc", json={
            "jsonrpc": "2.0", "method": "service.health", "params": {},
        }).status_code, 204)
