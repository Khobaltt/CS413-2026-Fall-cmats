from tempfile import TemporaryDirectory
import yaml
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator, FormatChecker

from app import create_app
from database.service import MAX_CASES, MAX_RECORDS
from database.storage import MAX_SNAPSHOTS, SQLiteStore
from support import Client, account
from database.validation import MAX_BODY_BYTES, MAX_DESCRIPTION, MAX_SOURCE_BYTES

API = "/api/v1"
PROGRAMS = API + "/programs"
COLLECTIONS = API + "/collections"
PROGRAM = {"name": "Arithmetic", "source": "6 * 7"}
COLLECTION = {"name": "Smoke tests"}
CASE = {"name": "Arithmetic", "source": "6 * 7",
        "expected": {"kind": "value", "value": "42"}}
SPEC = yaml.safe_load((Path(__file__).resolve().parents[1] / "openapi.yaml").read_text())


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.app = create_app(self.path)
        self.app.test_client_class = Client
        self.client, self.credentials = account(self.app)

    def check_schema(self, name, payload):
        schema = {"$ref": "#/components/schemas/" + name, "components": SPEC["components"]}
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)

    def success(self, response, status, schema):
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        self.assertEqual(response.content_type, "application/json")
        self.check_schema(schema, response.json)
        return response.json

    def error(self, response, status, code):
        error = self.success(response, status, "Error")["error"]
        self.assertEqual(error["code"], code)
        return error

    def program(self, payload=None):
        response = self.client.post(PROGRAMS, json=PROGRAM if payload is None else payload)
        program = self.success(response, 201, "ProgramResult")["program"]
        self.assertEqual(response.headers["ETag"], '"1"')
        return f"{PROGRAMS}/{program['id']}", program

    def collection(self, payload=None):
        response = self.client.post(COLLECTIONS, json=COLLECTION if payload is None else payload)
        collection = self.success(response, 201, "CollectionResult")["collection"]
        self.assertEqual(response.headers["ETag"], '"1"')
        return f"{COLLECTIONS}/{collection['id']}", collection

    def add_case(self, path, revision=1, **overrides):
        return self.client.post(path + "/cases", json=CASE | overrides,
                                headers={"If-Match": f'"{revision}"'})

    def test_health_methods_and_routes(self):
        self.assertEqual(self.success(self.client.get(API + "/health"), 200, "Health"),
                         {"status": "ok", "version": "1.0"})
        head = self.client.head(API + "/health")
        self.assertEqual((head.status_code, head.data, head.content_type),
                         (200, b"", "application/json"))
        self.error(self.client.get(API + "/none"), 404, "record_not_found")
        unsupported = self.client.patch(PROGRAMS)
        self.error(unsupported, 405, "method_not_allowed")
        self.assertEqual(set(unsupported.headers["Allow"].split(", ")), {"GET", "HEAD", "POST"})
        self.error(self.client.get(PROGRAMS + "/bad!"), 400, "invalid_request")
        self.error(self.client.get(API + "/health?limit=1"), 400, "invalid_request")
        self.error(self.client.post(PROGRAMS + "?limit=1", json=PROGRAM), 400, "invalid_request")

    def test_json_and_media_type(self):
        for mimetype in (None, "text/plain", "application/problem+json"):
            with self.subTest(mimetype=mimetype):
                response = self.client.post(PROGRAMS, data=json.dumps(PROGRAM), content_type=mimetype)
                self.error(response, 415, "unsupported_media_type")
        for data in (b"", b"{", b"[]", b"null", b'{"name":"x","source":NaN}',
                     b'{"name":"x","name":"y","source":"1"}', b'{"name":"\xff"}'):
            with self.subTest(data=data):
                response = self.client.post(PROGRAMS, data=data, content_type="application/json")
                self.error(response, 400, "invalid_request")
        self.success(self.client.post(PROGRAMS, data=json.dumps(PROGRAM),
                                      content_type="application/json; charset=UTF-8"),
                     201, "ProgramResult")
        oversized = self.client.post(PROGRAMS, data=b" " * (MAX_BODY_BYTES + 1),
                                     content_type="application/json")
        self.error(oversized, 413, "request_too_large")

    def test_program_crud(self):
        path, created = self.program(PROGRAM | {"name": " Arithmetic ", "source": " 6 * 7\n"})
        self.assertEqual(created["name"], "Arithmetic")
        self.assertEqual(created["source"], " 6 * 7\n")
        self.assertEqual(created["description"], "")
        self.assertEqual(created["created_at"], created["updated_at"])
        self.assertEqual(datetime.fromisoformat(created["created_at"]).utcoffset(), timedelta(0))
        page = self.success(self.client.get(PROGRAMS), 200, "ProgramPage")
        self.assertEqual(page, {"items": [created], "next_cursor": None})
        fetched = self.client.get(path)
        self.assertEqual(self.success(fetched, 200, "ProgramResult")["program"], created)
        self.assertEqual(fetched.headers["ETag"], '"1"')
        update = self.client.put(path, json=PROGRAM | {"source": "49", "description": "Square"},
                                 headers={"If-Match": '"1"'})
        record = self.success(update, 200, "ProgramResult")["program"]
        self.assertEqual(update.headers["ETag"], '"2"')
        self.assertEqual((record["id"], record["revision"], record["source"], record["description"]),
                         (created["id"], 2, "49", "Square"))
        self.assertEqual(record["created_at"], created["created_at"])
        self.assertGreaterEqual(record["updated_at"], created["updated_at"])
        deleted = self.client.delete(path, headers={"If-Match": '"2"'})
        self.assertEqual((deleted.status_code, deleted.data), (204, b""))
        self.error(self.client.get(path), 404, "record_not_found")
        self.assertEqual(self.client.get(PROGRAMS).json["items"], [])

    def test_collection_metadata_crud_preserves_cases(self):
        path, created = self.collection()
        self.assertEqual(created["cases"], [])
        added = self.success(self.add_case(path), 201, "CollectionResult")["collection"]
        self.assertEqual(self.success(self.client.get(COLLECTIONS), 200, "CollectionPage")["items"], [added])
        fetched = self.client.get(path)
        self.assertEqual(fetched.headers["ETag"], '"2"')
        self.assertEqual(self.success(fetched, 200, "CollectionResult")["collection"], added)
        update = self.client.put(path, json={"name": "Smoke", "description": "Local examples"},
                                 headers={"If-Match": '"2"'})
        changed = self.success(update, 200, "CollectionResult")["collection"]
        self.assertEqual(update.headers["ETag"], '"3"')
        self.assertEqual(changed["cases"], added["cases"])
        self.assertEqual((changed["name"], changed["description"]), ("Smoke", "Local examples"))
        self.assertEqual(changed["created_at"], created["created_at"])
        self.assertEqual(self.client.delete(path, headers={"If-Match": '"3"'}).status_code, 204)
        self.error(self.client.get(path), 404, "record_not_found")
        self.error(self.client.delete(path + "/cases/" + added["cases"][0]["id"]), 404, "record_not_found")
        self.assertEqual(self.client.get(COLLECTIONS).json["items"], [])

    def test_case_crud_and_order(self):
        path, _ = self.collection()
        first = self.add_case(path)
        self.assertEqual(first.headers["ETag"], '"2"')
        first_case = self.success(first, 201, "CollectionResult")["collection"]["cases"][0]
        self.assertEqual(first_case["description"], "")
        second = self.add_case(path, revision=2, name="Syntax", source="@",
                               expected={"kind": "error", "category": "syntax"})
        initial = self.success(second, 201, "CollectionResult")["collection"]["cases"]
        self.assertEqual([case["name"] for case in initial], ["Arithmetic", "Syntax"])
        case_url = f"{path}/cases/{first_case['id']}"
        changed = self.client.put(case_url, json=CASE | {"name": "Type", "source": "1 + true",
                                  "expected": {"kind": "error", "category": "type"}},
                                  headers={"If-Match": '"3"'})
        ordered = self.success(changed, 200, "CollectionResult")["collection"]["cases"]
        self.assertEqual(changed.headers["ETag"], '"4"')
        self.assertEqual([case["id"] for case in ordered], [case["id"] for case in initial])
        self.assertEqual(ordered[0]["name"], "Type")
        self.assertEqual(ordered[1], initial[1])
        deleted = self.client.delete(case_url, headers={"If-Match": '"4"'})
        remaining = self.success(deleted, 200, "CollectionResult")["collection"]["cases"]
        self.assertEqual(deleted.headers["ETag"], '"5"')
        self.assertEqual(remaining, [initial[1]])
        self.assertEqual(self.client.get(path).json["collection"]["cases"], remaining)

    def test_required_unknown_wrongly_typed_blank_and_oversized_fields(self):
        invalid_programs = [
            {}, {"name": "Missing source"}, {"source": "1"}, PROGRAM | {"unknown": 1},
            PROGRAM | {"id": "client"}, PROGRAM | {"name": None}, PROGRAM | {"name": " \t"},
            PROGRAM | {"name": "x" * 121}, PROGRAM | {"source": " \n"}, PROGRAM | {"source": 0},
            PROGRAM | {"source": "é" * (MAX_SOURCE_BYTES // 2 + 1)}, PROGRAM | {"source": "\ud800"},
            PROGRAM | {"description": False}, PROGRAM | {"description": "a" * (MAX_DESCRIPTION + 1)},
        ]
        for payload in invalid_programs:
            with self.subTest(fields=list(payload)):
                self.error(self.client.post(PROGRAMS, json=payload), 400, "invalid_request")
        self.assertEqual(self.client.get(PROGRAMS).json["items"], [])
        _, program = self.program({"name": " " + "a" * 120 + " ", "source": "é" * (MAX_SOURCE_BYTES // 2),
                                   "description": "x" * MAX_DESCRIPTION})
        self.assertEqual(len(program["name"]), 120)
        for payload in ({"description": ""}, COLLECTION | {"cases": []}, COLLECTION | {"description": None}):
            self.error(self.client.post(COLLECTIONS, json=payload), 400, "invalid_request")

    def test_case_expectations_and_failed_mutation(self):
        path, original = self.collection()
        invalid_cases = [
            {"name": "x", "source": "1"}, CASE | {"name": ""}, CASE | {"id": "id"},
            CASE | {"expected": None}, CASE | {"expected": {"kind": "value", "value": 42}},
            CASE | {"expected": {"kind": "value", "value": "x" * (MAX_SOURCE_BYTES + 1)}},
            CASE | {"expected": {"kind": "value", "value": "42", "extra": None}},
            CASE | {"expected": {"kind": "error", "category": "timeout"}},
            CASE | {"expected": {"kind": "error", "category": "type", "value": ""}},
        ]
        for payload in invalid_cases:
            with self.subTest(fields=list(payload)):
                response = self.client.post(path + "/cases", json=payload, headers={"If-Match": '"1"'})
                self.error(response, 400, "invalid_request")
        self.assertEqual(self.client.get(path).json["collection"], original)
        self.success(self.add_case(path, expected={"kind": "value", "value": ""}), 201, "CollectionResult")

    def test_duplicate_scopes_and_no_partial_update(self):
        first_path, _ = self.program()
        second_path, second = self.program(PROGRAM | {"name": "Second"})
        self.error(self.client.post(PROGRAMS, json=PROGRAM | {"name": " Arithmetic "}), 409, "duplicate_name")
        duplicate_update = self.client.put(second_path, json=PROGRAM, headers={"If-Match": '"1"'})
        self.error(duplicate_update, 409, "duplicate_name")
        self.assertEqual(self.client.get(second_path).json["program"], second)
        self.assertEqual(self.client.put(first_path, json=PROGRAM, headers={"If-Match": '"1"'}).status_code, 200)
        first_collection, _ = self.collection({"name": PROGRAM["name"]})
        self.error(self.client.post(COLLECTIONS, json={"name": " Arithmetic "}), 409, "duplicate_name")
        second_collection, _ = self.collection()
        first = self.success(self.add_case(first_collection), 201, "CollectionResult")["collection"]
        self.success(self.add_case(second_collection), 201, "CollectionResult")
        self.error(self.add_case(first_collection, revision=2, name=" Arithmetic "), 409, "duplicate_name")
        self.assertEqual(self.client.get(first_collection).json["collection"], first)
        self.success(self.add_case(first_collection, revision=2, name="arithmetic"), 201, "CollectionResult")

    def test_missing_and_stale_preconditions(self):
        path, original = self.program()
        for method in ("put", "delete"):
            send = getattr(self.client, method)
            for missing_tag in ({}, {"If-Match": '"999"'}):
                self.error(send(PROGRAMS + "/missing", headers=missing_tag), 404, "record_not_found")
            self.error(send(path), 428, "precondition_required")
            for malformed in ('W/"1"', '*', '1', '""', '"01"', '"1", "2"'):
                self.error(send(path, headers={"If-Match": malformed}), 400, "invalid_request")
            error = self.error(send(path, headers={"If-Match": '"999"'}), 409, "revision_conflict")
            self.assertEqual(error["current_revision"], 1)
        self.assertEqual(self.client.get(path).json["program"], original)
        collection, _ = self.collection()
        self.error(self.client.delete(collection + "/cases/missing"), 404, "record_not_found")
        added = self.success(self.add_case(collection), 201, "CollectionResult")["collection"]
        case_url = f"{collection}/cases/{added['cases'][0]['id']}"
        self.error(self.client.delete(case_url), 428, "precondition_required")
        self.error(self.client.delete(case_url, headers={"If-Match": '"1"'}), 409, "revision_conflict")
        self.assertEqual(self.client.get(collection).json["collection"], added)

    def test_program_snapshot_pagination(self):
        _, first = self.program({"name": "Zulu", "source": "1"})
        second_path, second = self.program({"name": "Beta", "source": "2"})
        third_path, third = self.program({"name": "Alpha", "source": "3"})
        page = self.success(self.client.get(PROGRAMS + "?limit=1"), 200, "ProgramPage")
        self.assertEqual(page["items"], [first])
        cursor = page["next_cursor"]
        self.assertEqual(self.client.get(PROGRAMS + "?limit=1").json["next_cursor"], cursor)
        self.assertEqual(self.client.put(second_path, json=PROGRAM, headers={"If-Match": '"1"'}).status_code, 200)
        self.assertEqual(self.client.delete(third_path, headers={"If-Match": '"1"'}).status_code, 204)
        _, added = self.program({"name": "Added", "source": "4"})
        second_page = self.success(self.client.get(PROGRAMS, query_string={"limit": 1, "cursor": cursor}),
                                   200, "ProgramPage")
        self.assertEqual(second_page["items"], [second])
        self.assertEqual(self.client.get(PROGRAMS, query_string={"cursor": second_page["next_cursor"]}).json,
                         {"items": [third], "next_cursor": None})
        self.assertEqual(self.client.get(PROGRAMS, query_string={"limit": 2, "cursor": cursor}).json,
                         {"items": [second, third], "next_cursor": None})
        self.assertEqual(self.client.get(PROGRAMS).json["items"][-1], added)
        self.error(self.client.get(COLLECTIONS, query_string={"cursor": cursor}), 400, "invalid_request")
        restarted = create_app(self.path)
        restarted.test_client_class = Client
        new_client = restarted.test_client()
        self.assertEqual(new_client.login(self.credentials).status_code, 200)
        self.error(new_client.get(PROGRAMS, query_string={"cursor": cursor}), 400, "invalid_request")

    def test_collection_snapshot_includes_old_case_versions(self):
        self.collection({"name": "First"})
        path, _ = self.collection({"name": "Second"})
        old = self.success(self.add_case(path), 201, "CollectionResult")["collection"]
        cursor = self.client.get(COLLECTIONS + "?limit=1").json["next_cursor"]
        case_id = old["cases"][0]["id"]
        changed = self.client.put(f"{path}/cases/{case_id}", json=CASE | {"source": "42"},
                                  headers={"If-Match": '"2"'})
        self.success(changed, 200, "CollectionResult")
        second = self.success(self.client.get(COLLECTIONS, query_string={"cursor": cursor}),
                              200, "CollectionPage")
        self.assertEqual(second, {"items": [old], "next_cursor": None})
        self.assertEqual(self.client.get(path).json["collection"]["cases"][0]["source"], "42")

    def test_page_boundaries_and_capacity(self):
        for query in ("limit=0", "limit=-1", "limit=101", "limit=1.2", "limit=1&limit=2",
                      "cursor=", "cursor=" + "a" * 32, "other=1"):
            self.error(self.client.get(PROGRAMS + "?" + query), 400, "invalid_request")
        self.assertEqual(self.client.get(PROGRAMS + "?limit=100").json, {"items": [], "next_cursor": None})
        path, _ = self.program({"name": "First", "source": "1"})
        self.program({"name": "Second", "source": "1"})
        initial = self.client.get(PROGRAMS + "?limit=1").json["next_cursor"]
        for revision in range(1, MAX_SNAPSHOTS):
            update = self.client.put(path, json=PROGRAM, headers={"If-Match": f'"{revision}"'})
            self.assertEqual(update.status_code, 200)
            self.assertIsNotNone(self.client.get(PROGRAMS + "?limit=1").json["next_cursor"])
        self.assertEqual(self.client.put(path, json=PROGRAM,
                         headers={"If-Match": f'"{MAX_SNAPSHOTS}"'}).status_code, 200)
        self.error(self.client.get(PROGRAMS + "?limit=1"), 409, "capacity_limit")
        self.assertEqual(self.client.get(PROGRAMS, query_string={"cursor": initial}).status_code, 200)
        self.assertEqual(len(self.client.get(PROGRAMS + "?limit=100").json["items"]), 2)

    def test_atomic_concurrent_program_updates(self):
        path, original = self.program()
        barrier = Barrier(2)

        def update(source):
            with self.app.test_client() as client:
                client.set_session(self.client.session_id())
                client.bootstrap()
                barrier.wait(timeout=5)
                return client.put(path, json=PROGRAM | {"source": source}, headers={"If-Match": '"1"'})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = sorted(pool.map(update, ("100", "200")), key=lambda response: response.status_code)
        record = self.success(responses[0], 200, "ProgramResult")["program"]
        conflict = self.error(responses[1], 409, "revision_conflict")
        self.assertEqual((record["revision"], conflict["current_revision"], record["id"]),
                         (2, 2, original["id"]))
        self.assertIn(record["source"], ("100", "200"))
        self.assertEqual(self.client.get(path).json["program"], record)

    def test_program_update_and_delete_leave_case_snapshot_intact(self):
        program_path, _ = self.program()
        collection_path, _ = self.collection()
        snapshot = self.success(self.add_case(collection_path), 201, "CollectionResult")["collection"]
        self.assertEqual(self.client.put(program_path, json=PROGRAM | {"source": "99"},
                         headers={"If-Match": '"1"'}).status_code, 200)
        self.assertEqual(self.client.delete(program_path, headers={"If-Match": '"2"'}).status_code, 204)
        self.assertEqual(self.client.get(collection_path).json["collection"], snapshot)

    def test_case_and_total_capacity_and_reuse(self):
        collection_path, _ = self.collection()
        for count in range(MAX_CASES):
            self.assertEqual(self.add_case(collection_path, revision=count + 1, name=f"Case {count}").status_code, 201)
        full = self.client.get(collection_path).json["collection"]
        self.error(self.add_case(collection_path, revision=MAX_CASES + 1), 409, "capacity_limit")
        self.assertEqual(self.client.get(collection_path).json["collection"], full)
        for count in range(MAX_RECORDS - MAX_CASES - 1):
            self.assertEqual(self.client.post(PROGRAMS, json=PROGRAM | {"name": f"Program {count}"}).status_code, 201)
        self.error(self.client.post(COLLECTIONS, json={"name": "Capacity"}), 409, "capacity_limit")
        self.error(self.client.post(PROGRAMS, json=PROGRAM), 409, "capacity_limit")
        self.assertEqual(self.client.delete(collection_path,
                         headers={"If-Match": f'"{MAX_CASES + 1}"'}).status_code, 204)
        self.collection({"name": "Capacity"})

    def test_unexpected_errors_are_generic_json(self):
        with patch.object(SQLiteStore, "page", side_effect=RuntimeError("secret failure details")):
            with self.assertLogs(self.app.logger, level="ERROR"):
                response = self.client.get(PROGRAMS)
        self.assertEqual(self.error(response, 500, "internal_error")["message"],
                         "An unexpected error occurred.")


if __name__ == "__main__":
    unittest.main()
