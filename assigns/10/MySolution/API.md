# LAMBDA-studio API v1

The base URL is `http://127.0.0.1:9000/api/v1`. Send UTF-8 JSON with
`Content-Type: application/json` for requests with a body. Reads and
successful writes return JSON. HEAD is also available on GET routes and
returns headers without a body. Top-level deletes return an empty 204 response.
The API stores LAMBDA source as text. The studio sends saved test sources
through the separate LAMBDA3 boundary documented in [Assign07/RPC.md](Assign07/RPC.md).
See [openapi.yaml](openapi.yaml) for machine-readable schemas and examples.

| Method and path relative to base | Request | Successful response |
| --- | --- | --- |
| GET /health | none | 200 `{"status":"ok","version":"1.0"}` |
| GET /auth/csrf | Origin or same-origin Fetch Metadata, `X-CSRF-Bootstrap: 1` | 200 `{"csrf_token":"<TOKEN>"}` |
| POST /auth/register | `username`, `password` and anonymous CSRF | 202 generic acknowledgement |
| POST /auth/login | `username`, `password` and CSRF | 200 `{"csrf_token":"<TOKEN>"}` and rotated cookies |
| POST /auth/logout | Valid session and CSRF | 204, cookies cleared |
| GET /auth/me | Valid session | 200 `{"id":"<ACCOUNT_ID>","username":"demo-user"}` |
| PUT /auth/password | `current_password`, `new_password`, valid session and CSRF | 200 `{"csrf_token":"<TOKEN>"}` and rotated cookies |
| POST /programs | Program input | 201 `{"program": Program}` and ETag |
| GET /programs | `limit`, `cursor` | 200 `{"items":[Program, ...],"next_cursor":string or null}` |
| GET /programs/{id} | none | 200 `{"program": Program}` and ETag |
| PUT /programs/{id} | Program input and If-Match | 200 `{"program": Program}` and ETag |
| DELETE /programs/{id} | If-Match | 204 |
| POST /collections | Collection input | 201 `{"collection": Collection}` and ETag |
| GET /collections | `limit`, `cursor` | 200 `{"items":[Collection, ...],"next_cursor":string or null}` |
| GET /collections/{id} | none | 200 `{"collection": Collection}` and ETag |
| PUT /collections/{id} | Collection input and If-Match | 200 `{"collection": Collection}` and ETag |
| DELETE /collections/{id} | If-Match | 204 |
| POST /collections/{id}/cases | Case input and collection If-Match | 201 `{"collection": Collection}` and ETag |
| PUT /collections/{id}/cases/{case_id} | Case input and collection If-Match | 200 `{"collection": Collection}` and ETag |
| DELETE /collections/{id}/cases/{case_id} | Collection If-Match | 200 `{"collection": Collection}` and ETag |

## Authentication, request protection and ownership

The public surface consists of `/`, `/signin`, `/register`, studio assets,
health, CSRF bootstrap, registration, login, and the separate public
`POST /rpc` service. Every other authentication or library route requires a
valid session. The service uses one exact configured origin and sends no CORS
headers. API errors return JSON.

Bootstrap with `GET /api/v1/auth/csrf` and `X-CSRF-Bootstrap: 1`. HTTP clients
must send the exact `Origin` header. A same-origin browser GET that omits
`Origin` supplies browser-generated `Sec-Fetch-Site: same-origin`. The host
must match the configured origin. The reply sets an HttpOnly CSRF cookie and
returns the signed token in the JSON field `csrf_token`. Keep that value in
memory and send it verbatim as `X-CSRF-Token: <TOKEN>`, with the cookie
automatically attached. Tokens last ten minutes and bind to either an
anonymous context or the active session through a server-keyed derivation. All authentication and
library mutations require this header, the cookie, and the exact `Origin`.
If already signed in, use the session-bound token even for register and login.
The studio also sends the token on reads to detect a session switch across tabs.
Ordinary authenticated reads can omit the token and do not change saved records.

The browser automatically attaches `lambda_session` on loopback HTTP, or
`__Host-lambda_session` over HTTPS. Both cookies are host-only, HttpOnly,
SameSite=Lax, and Path=/. HTTPS adds Secure and the `__Host-` prefix to both.
The server expires sessions after 30 minutes of idle time or 12 hours total.
Sign-in rotates any active session. Password change revokes all sessions for
that account and issues a fresh session and CSRF token. Logout revokes the
current session and clears both cookies. Session and CSRF state expire at
process restart. The account, verifier, and library data persist.

Registration and login accept exactly `username` and `password`. The username
is trimmed, checked against `[A-Za-z0-9][A-Za-z0-9_-]{2,31}`, and stored lowercase.
Valid registrations and duplicates return the identical 202 body with a
message to try signing in. Invalid syntax or weak passwords receive 400
independently of username availability. Login returns identical 401 errors
for wrong, unknown or unverifiable credentials. Password change accepts
exactly `current_password` and `new_password`. The password policy and
throttling windows are documented in [README.md](README.md).

Every request scopes records to the immutable account ID resolved from the
verified session. Cases inherit their collection’s owner. Request bodies,
paths and queries carry resource data only. Another account’s record
produces the same 404 as an unknown record.

## Records and validation

| Record | Write fields | Additional response fields |
| --- | --- | --- |
| Program | `name`, `source`, optional `description` | `id`, `created_at`, `updated_at`, `revision` |
| Collection | `name`, optional `description` | `id`, `created_at`, `updated_at`, `revision`, ordered `cases` |
| Case | `name`, `source`, `expected`, optional `description` | `id` |

Fields are strings except `revision` (positive integer), `expected` (tagged
object), and `cases` (array of full case records). Timestamps are UTC ISO
8601. IDs are service-generated opaque strings. Path IDs accept 1–64 ASCII
letters, digits, underscores, or hyphens. Descriptions default to the empty
string on each write. Unknown fields, duplicate JSON keys, and invalid Unicode
are rejected. Source must contain a non-whitespace character and is stored
verbatim. Names are trimmed and must be nonempty. Name uniqueness is
case-sensitive and scoped to one account and resource kind or one parent collection.

The exact allowed expectation shapes are
`{"kind":"value","value":"42"}`, `{"kind":"error","category":"syntax"}`,
and `{"kind":"error","category":"type"}`. Value matching compares the
formatted LAMBDA3 value as a string. Only the corresponding LAMBDA3
syntax or type error satisfies an error expectation.

| Limit | Maximum |
| --- | --- |
| Name after trimming | 120 Unicode characters |
| Source | 16,384 UTF-8 bytes |
| Description | 2,000 Unicode characters |
| Expected formatted value | 16,384 UTF-8 bytes |
| Raw HTTP request body | 524,288 bytes |
| Page size | 100 records, default 50 |
| Cases per collection | 25 |
| Total programs, collections, and cases combined | 100 per account |
| Distinct retained pagination snapshots | 64 per account, 256 process-wide |

## Revisions and pagination

New programs and collections start at revision 1. An item response that
returns a revision after a create, get, or mutation sends that revision
as a strong quoted ETag, such as `"1"`. PUT and DELETE require the exact
current ETag in `If-Match`. Case mutations use the collection tag.
A successful update increases that revision by one and updates the timestamp.
Updating collection metadata preserves its case order. Case creation appends
to the collection, and case updates preserve position and ID. Deleting a
collection deletes its cases. A program's deletion has no effect on test
case source snapshots. Lookups, revision checks, and changes run as one
atomic operation. A missing valid record ID is reported before precondition
validation, including a missing case in an existing collection.

List results are ordered by insertion. The first page captures the full
ordered record representations, including collection cases. The service
retains that snapshot only if another page is needed and reuses it for
identical first-page result sets. Random opaque tokens identify a snapshot's
resource and position. A later page can supply a different valid limit.
Tokens can be replayed and expire after 10 minutes or on service restart. Every page
uses the captured representations, even after changes and deletions. A
cursor from another account, resource, or process returns 400. If retention is full,
starting another distinct multi-page snapshot returns 409. Single-page
requests and existing cursor chains can still proceed. Query parameters
may appear once and are accepted only on the two list routes.

SQLite commits each successful mutation before the response is returned.
A collection and its ordered case snapshots are updated in one transaction.
A server restart clears pagination snapshots and preserves the saved records.

## Errors

Every error has a JSON body with the shape
`{"error":{"code":"invalid_request","message":"..."}}`.
Revision conflicts also include `current_revision` inside `error`.

| HTTP status | Code | Condition |
| --- | --- | --- |
| 400 | `invalid_request` | malformed JSON, invalid fields, query, path IDs or ETags |
| 401 | `authentication_required`, `invalid_credentials` | missing or invalid session, rejected credentials |
| 403 | `invalid_origin`, `invalid_csrf` | failed origin or CSRF validation |
| 404 | `record_not_found` | unknown or foreign-owned record, or unknown route |
| 405 | `method_not_allowed` | unsupported method on a known route, with Allow header |
| 409 | `duplicate_name` | existing name in the same scope |
| 409 | `revision_conflict` | a valid but stale If-Match |
| 409 | `capacity_limit` | a record, case, or snapshot capacity is reached |
| 413 | `request_too_large` | oversized HTTP body |
| 415 | `unsupported_media_type` | wrong content type for a JSON body |
| 428 | `precondition_required` | missing If-Match for an existing record |
| 429 | `rate_limited` | credential attempt window exhausted |
| 503 | `session_capacity` | session capacity reached |
| 500 | `internal_error` | unexpected server failure |

## HTTP examples

Cookie values, passwords and CSRF tokens below are placeholders. The server
sets the cookies and a browser sends them automatically.

```http
GET /api/v1/auth/csrf
Origin: http://127.0.0.1:9000
X-CSRF-Bootstrap: 1

HTTP/1.1 200 OK
Set-Cookie: lambda_csrf=<ANON_CSRF>; HttpOnly; Path=/; SameSite=Lax

{"csrf_token":"<ANON_CSRF>"}
```

```http
POST /api/v1/auth/register
Origin: http://127.0.0.1:9000
Cookie: lambda_csrf=<ANON_CSRF>
X-CSRF-Token: <ANON_CSRF>
Content-Type: application/json

{"username":"demo-user","password":"<PASSWORD>"}

HTTP/1.1 202 Accepted

{"message":"If those details were eligible, the account is ready. Try signing in."}
```

```http
POST /api/v1/auth/login
Origin: http://127.0.0.1:9000
Cookie: lambda_csrf=<ANON_CSRF>
X-CSRF-Token: <ANON_CSRF>
Content-Type: application/json

{"username":"demo-user","password":"<PASSWORD>"}

HTTP/1.1 200 OK
Set-Cookie: lambda_session=<SESSION>; HttpOnly; Path=/; SameSite=Lax
Set-Cookie: lambda_csrf=<SESSION_CSRF>; HttpOnly; Path=/; SameSite=Lax

{"csrf_token":"<SESSION_CSRF>"}
```

```http
POST /api/v1/programs
Origin: http://127.0.0.1:9000
Cookie: lambda_session=<SESSION>; lambda_csrf=<SESSION_CSRF>
X-CSRF-Token: <SESSION_CSRF>
Content-Type: application/json

{"name":"Arithmetic","source":"6 * 7"}

HTTP/1.1 201 Created
ETag: "1"

{"program":{"id":"example","name":"Arithmetic","source":"6 * 7","description":"","created_at":"2026-12-09T18:00:00+00:00","updated_at":"2026-12-09T18:00:00+00:00","revision":1}}
```

```http
GET /api/v1/programs
Cookie: lambda_session=<EXPIRED_SESSION>

HTTP/1.1 401 Unauthorized

{"error":{"code":"authentication_required","message":"Sign in to continue."}}
```

```http
DELETE /api/v1/programs/example
Origin: http://127.0.0.1:9000
Cookie: lambda_session=<SESSION>
If-Match: "1"

HTTP/1.1 403 Forbidden

{"error":{"code":"invalid_csrf","message":"Refresh the security token and try again."}}
```

```http
GET /api/v1/programs/example
Cookie: lambda_session=<OTHER_ACCOUNT_SESSION>

HTTP/1.1 404 Not Found

{"error":{"code":"record_not_found","message":"The record does not exist."}}
```

```http
DELETE /api/v1/programs/example
Origin: http://127.0.0.1:9000
Cookie: lambda_session=<SESSION>; lambda_csrf=<SESSION_CSRF>
X-CSRF-Token: <SESSION_CSRF>
If-Match: "1"

HTTP/1.1 409 Conflict

{"error":{"code":"revision_conflict","message":"The record has changed.","current_revision":2}}
```
