# Testing

Run the commands in [README.md](README.md) from `MySolution/`.

## HTTP API

Tests use Flask's HTTP test client and check JSON response bodies against
the schemas in `openapi.json`. Each test starts with an empty store and
creates fixture records through the REST interface.

| Behavior | Tests |
| --- | --- |
| Health, known and unknown routes, methods, content types, and malformed bodies | `test_health_methods_and_routes`, `test_json_and_media_type` |
| Program CRUD, full records, UTC dates, and revision tags | `test_program_crud` |
| Collection CRUD, metadata changes, retained cases, and cascading deletion | `test_collection_metadata_crud_preserves_cases` |
| Case creation, edits at the same position, deletion, and ordered retrieval | `test_case_crud_and_order` |
| Missing, mistyped, blank, oversized, and unknown fields and expectation variants | `test_required_unknown_wrongly_typed_blank_and_oversized_fields`, `test_case_expectations_and_failed_mutation` |
| Scoped name uniqueness, missing IDs, and unchanged records after rejected writes | `test_duplicate_scopes_and_no_partial_update`, `test_missing_and_stale_preconditions` |
| Bounded pages, snapshot capacity, token replay, foreign and expired tokens, and captured records after edits or deletes | `test_page_boundaries_and_capacity`, `test_program_snapshot_pagination`, `test_collection_snapshot_includes_old_case_versions` |
| Two concurrent same-revision writes with exactly one success | `test_atomic_concurrent_program_updates` |
| Program changes and deletion preserve saved case source | `test_program_update_and_delete_leave_case_snapshot_intact` |
| Case and overall capacity and restored capacity after deletion | `test_case_and_total_capacity_and_reuse` |
| Generic JSON 500 with internal details kept in server logs | `test_unexpected_errors_are_generic_json` |

## Studio integration

| Behavior | Tests |
| --- | --- |
| Save, reopen in a new document, edit, keep stale edits visible, and reload the current server copy | `program saves across separate studio documents and stale edits can reload` |
| Create, edit, delete, and reload cases. Compare real value, syntax, and type responses. Continue after an unexpected runtime error and preserve the result's case ID and source during edits | `collections run real LAMBDA3 cases and retain the run snapshot during edits` |

## Observed results

- Python 3.12.14 with Flask 3.1.3 passed all 16 HTTP API tests.
  The concurrent update test observed HTTP 200 and 409 with a final revision of 2.
- Node.js 24.22.3 with jsdom 26.1.0 passed both studio integration tests
  against the submitted storage server and the supplied Assign07 LAMBDA3
  server over loopback HTTP. The run reported three passes for a formatted
  value, a syntax error, and a type-checking error, plus one failure for a
  runtime error. The result for the edited case retained its original name,
  case ID, source, and expectation.
- Studio workflow automation used a simulated browser document. Visual
  rendering in Chromium remains unverified. Use the README walkthrough for
  a manual browser check.
