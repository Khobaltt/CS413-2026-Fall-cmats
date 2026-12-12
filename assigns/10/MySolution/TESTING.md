# Testing and observed results

Run the commands in [README.md](README.md). Codex observed **29 Python tests
passing** under Python 3.12.16 and **1 browser integration test passing**
with Node.js 24.22.3 and headless Chromium 158.0.8127.0. The browser test used
a local Chromium executable via `LAMBDA_CHROMIUM`. Tests that need a database use a temporary directory. Authentication tests and the Chromium walkthrough exercise real password verification.

| Requirement | Test evidence and observed result |
| --- | --- |
| Registration, username, password policy and NFC | `test_registration_policy_generic_duplicates_and_nfc` checks invalid fields and the blocklist, identical duplicate acknowledgement with one row, composed/decomposed login equivalence, and a 256-code-point password. |
| Valid, wrong, unknown and malformed verifiers | `test_generic_bad_credentials_malformed_verifier_and_upgrade` observes equal wrong/unknown errors, closed failure on malformed data, and an upgraded, still-verifiable old hash. |
| Cookie flags and session lifecycle | `test_cookie_flags_login_logout_and_password_session_rotation` rejects old login/password sessions and the old CSRF token, verifies revocation and confirms new-password login. `test_https_cookie_contract` inspects cookies for a configured HTTPS request. |
| Invalid sessions and redaction | `test_session_required_and_idle_absolute_expiry` covers missing and malformed cookies on all library routes and advances a test clock through idle and absolute expiry. `test_bounded_throttle_and_generic_logs` asserts public profile fields and checks errors/logs for a password, verifier, session ID and CSRF token after injected account-store failure. |
| CSRF and Origin | `test_csrf_origin_all_mutations_and_safe_reads` exercises every mutation with invalid Origin, missing token or invalid token, checks bootstrap rejection and basic read behavior. `test_cookie_flags_login_logout_and_password_session_rotation` also verifies context rotation. |
| Account isolation | `test_ownership_and_cursor_isolation` exercises list, get, replace, delete, nested cases, duplicate names across users, attempts to supply an owner, cursor replay and expiry. |
| Assign09 behavior | `test_program_crud`, `test_case_crud_and_order`, `test_collection_metadata_crud_preserves_cases`, `test_missing_and_stale_preconditions`, `test_program_snapshot_pagination`, and `test_collection_snapshot_includes_old_case_versions` validate OpenAPI response schemas, ETags, order and full snapshots. |
| Capacity, validation and transaction concurrency | `test_case_and_total_capacity_and_reuse`, `test_page_boundaries_and_capacity`, `test_duplicate_scopes_and_no_partial_update`, `test_json_and_media_type`, `test_required_unknown_wrongly_typed_blank_and_oversized_fields`, and `test_atomic_concurrent_program_updates` show invalid writes preserve state and one simultaneous stale update returns 409. |
| Throttling | `test_bounded_throttle_and_generic_logs` confirms a blocked attempt does not extend the window. `test_password_and_registration_have_separate_rate_limits` checks both endpoint budgets independently. |
| Durable restart, backup and restore | `test_restart_and_validated_backup_restore` shows saved rows survive restart, old sessions fail, the password still works, a validated snapshot restores earlier data, and invalid backup data is rejected. |
| Transaction interruption | `test_process_crash_before_and_after_commit` kills a subprocess at each boundary, checks SQLite integrity and reads back either the old collection or the entire updated collection. |
| LAMBDA3 | `test_real_lambda_value_type_syntax_and_compilation` runs the real language backend and verifies `42`, `sint`, syntax and type errors, and both compiler response shapes. `test_rpc_validation_and_notifications` covers malformed JSON, invalid params, unknown methods and notification handling. |
| Studio | The browser test registers, signs in, saves and reopens a program, creates a value and a type-error case, edits a case while a real RPC reply is in flight and verifies both results and their original case IDs/source snapshots, revokes the session through HTTP, then signs back in without losing the unsaved edit. |

The test clock, injected log error, process-death hook and browser timing gate are test-only helpers.
The successful browser and RPC tests use the production authentication and
LAMBDA3 code paths. The HTTPS test verifies cookie headers in the test client.
Live TLS deployment, cross-network access, operating-system power failure and
the student’s live presentation remain outside the observed test run.

## Local automated test results

- `python -m unittest discover -s tests -v` — 29 tests passed.
- `npm test` — 1 Chromium integration test passed.

## Manual walkthrough

From `MySolution/`, activate the virtual environment and run `python app.py`.
Open http://127.0.0.1:9000/ in your browser.

- [x] **Register and sign in.** Create a test account. Try an incorrect
  password and confirm sign-in fails. Then use the correct password and
  confirm the studio opens.
- [x] **Save and reopen a program.** Save a program named `Manual arithmetic`
  with source `6 * 7`. Refresh the page, reopen the program, and verify
  that its name and source are still there.
- [x] **Run a value case and a type-error case.** Create a collection with
  `6 * 7` expecting the value `42` and `true + 1` expecting a type error.
  Run the saved cases and verify that both pass.
- [x] **Check draft recovery.** Change the program source to `7 * 7`
  without saving. Leave the tab open, stop and restart the server, then
  try to save. Confirm the app prompts you to sign in. Sign in as the same
  user, verify that the editor still shows `7 * 7`, and save the draft.
- [x] **Check saved data after restart.** Reopen `Manual arithmetic` and
  confirm that it now contains `7 * 7`. Reopen the collection and verify
  that both saved cases still pass.
- [x] **Check account isolation.** Sign out, register a second test account,
  and sign in. Verify that the first account’s program and collection
  are absent from the second account’s lists.

**Observed results:** All six manual checks passed. After restarting the
server, I signed in again and recovered the unsaved `7 * 7` draft. Both
saved collection cases still passed, and the second account could not
see the first account’s program or collection in the studio.
