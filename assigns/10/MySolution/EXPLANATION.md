# Project explanation

```mermaid
flowchart TD
    B["Browser studio"] --> F["Registration and sign-in forms"]
    B --> S["REST storage adapter"]
    F --> A["Authentication adapter"]
    S --> A
    A --> G["Authentication routes"]
    A --> R["Versioned library REST API"]
    G --> P["Argon2id password verification"]
    G --> C["Session and CSRF checks"]
    R --> C
    P --> D["SQLite accounts and owned records"]
    R --> D
    B --> L["Public LAMBDA3 JSON-RPC"]
    L --> E["Parser, type checker, evaluator, compilers"]
```

## Sign-in and saving a program

Registration trims and lowercases the handle and validates password length,
NFC and the blocklist. The accounts table has unique username and immutable
ID columns. Registration hashes the password before a parameterized insert
with an ignored username conflict. Both outcomes acknowledge the attempt.
A valid sign-in checks the Argon2id PHC verifier, rotates the session, and
issues a cookie. An unknown account goes through a dummy verifier. The
`/auth/me` response contains the account ID and handle. Fixed-window
throttles protect expensive password operations and expire automatically.

The browser first requests a signed CSRF token. The API validates the
configured host and exact Origin or same-origin browser metadata (bootstrap
GET). The token starts in an anonymous context and is bound to the new
session after authentication. On mutations the API checks the exact Origin,
cookie/header match, signature, age and binding. This blocks form-based
requests from an unrelated origin even if the browser sends cookies.
The session cookie contains the random ID and remains HttpOnly. The CSRF
token lives in memory in the auth adapter. Sensitive request bodies,
verifiers and cookies are excluded from application logs.

Save passes through `StorageAdapter`, the auth adapter and the versioned
REST API. The server validates the cookie, expiry and revocation, then
constructs the store using the session's account ID. The storage query
filters on that ID. An update reads the row and checks `If-Match` inside the
same transaction as the write. Two requests carrying revision 1 produce
one committed revision 2 and one 409. The editor keeps its draft on a
conflict and lets the user reload the server version. A foreign record
returns the same 404 as a missing one. The domain service preserves the
Assign09 validation and capacity checks, now against owner-scoped rows.

Logout invalidates the server-side entry and clears both cookies. Password
change checks the old verifier, commits a replacement and revokes all
existing sessions before setting the new cookie. Process-local session state
avoids bringing back sessions from a backup. This design assumes one serving
process. Session and cursor loss at restart is a usability tradeoff.

## SQLite and recovery

`accounts` stores opaque ID, normalized username and the encoded password
verifier. The `records` table has a foreign key to the account, a constrained
resource kind, unique ID and per-owner/kind name uniqueness. Its insertion
sequence orders lists. The JSON document column stores revision, timestamps
and source. A collection document includes an ordered array of case IDs,
source snapshots and expectations. This small per-account limit makes
rewriting a whole collection practical. One SQL row update replaces the array
and increments the revision together. Parameterized reads and writes scope
by owner, resource kind and ID. No records need to be read to interpret an
RPC source string.

Pagination captures complete record representations. A cursor binds to the
account, kind and position and expires after ten minutes. Even when a
collection changes, its snapshot contains the previous ordered case records.
Record capacity is 100 items per account including cases, with 25 cases per
collection. Snapshots use memory with both account and process limits.

WAL allows readers to see committed snapshots while a writer holds its
transaction. `BEGIN IMMEDIATE` serializes competing writes before they
read revisions. `synchronous=FULL` requests a WAL sync at commit.
The HTTP fault test exits a child process with the collection update written
before commit, then repeats just after commit. The restarted service sees
the original revision and no case in the first run, then the next revision
and complete case in the second. Both pass SQLite integrity and foreign-key
checks. The test simulates abrupt process death and does not measure
hardware power-loss behavior.

An online backup uses SQLite’s backup API. Offline restore validates a
source snapshot and copies it through SQLite, preserving database
consistency. The recovery test signs in against the restored database and
compares the restored program with its original JSON representation.

## LAMBDA3 from source to result

Open `Assig07/LAMBDA3/lambda3.py` at `_tokens`, `_Parser`,
`d0exp_typecheck`, `d0exp_evaluate`, `d0exp_compile`, and
`d0exp_compile_js`.

1. The scanner matches tokens at successive source offsets and skips
   whitespace and comments. It retains offsets to report line and column.
   The parser groups expressions using precedence and builds typed-class
   AST nodes such as `D0Eop2`, `D0Evar` and `D0Elam`.
2. The type checker walks the AST with a type environment. It adds bindings
   for local variables, creates type variables as needed and unifies
   constraints. Multiplication requires two `sint` operands and returns
   `sint`. An unknown variable or incompatible operands raises
   `TypeCheckError`, separate from parse errors.
3. The evaluator is call-by-value. An application evaluates the function
   and argument first. A closure carries the definition environment, and
   applying it links the argument binding with `ENVcns`. Variable lookup
   searches from the newest binding outward. Recursive closures also bind
   their own function name. Conditional evaluation selects just one branch.
4. The Python and JavaScript compilers lower expressions to temporaries
   in evaluation order. For `6 * 7`, Python emits `_v1 = 6`,
   `_v2 = 7` and `_v3 = (_v1 * _v2)`. JavaScript emits the corresponding
   `let` assignments. Generated code is returned as text. A compile request
   does not execute the generated program.
5. The independent RPC boundary validates method and parameter shapes, then
   runs parsing and the requested source operation in a bounded child
   process. Syntax and type failures become JSON-RPC errors `-32010` and
   `-32011`. Timeouts become `-32012`. Successful interpretation returns
   the formatted type and value. The studio receives both success and
   error as JSON-RPC responses.

### Trace `let x = 6 in x * 7 end`

| Stage | Observed representation |
| --- | --- |
| Scan | `let`, `x`, `=`, `6`, `in`, `x`, `*`, `7`, `end`, EOF |
| Parse | `D0Elets` with a `D0Cval` binding `x` to `D0Eint(6)`, and a `D0Eop2("*", D0Evar("x"), D0Eint(7))` body |
| Type | Binding `x: sint` and literal `7: sint` satisfy multiplication, producing `TSint()` |
| Evaluate | Environment binds `x` to `D0Vint(6)`. The body returns `D0Vint(42)`. |
| RPC result | `{"type":"sint","value":"42"}` |

`true + 1` reaches the checker and produces a type error, while an incomplete
`let` fails in the parser. The test suite checks both and exercises compiler
result shapes for Python and JavaScript.

## Live walkthrough

1. Start the app with `python app.py`. Register a temporary account with
   a freshly generated password, then sign in.
2. Save a program named Arithmetic with source `6 * 7`. Reload the browser,
   select the saved program and open it. The saved source should be visible.
   To show stale-write behavior, open the same program in a second tab,
   save an update in one tab, then submit the prior revision in the other.
3. Create a collection. Add one case with source `6 * 7` and formatted value
   `42`. Add another with source `true + 1` and expected Type error. Run
   the saved cases. Expand each Source snapshot and show its associated result.
   The runner clones the selected collection before issuing any RPC
   request, so later editor changes cannot reassign these results.
4. Edit the program without saving. Stop and restart the service from the
   terminal, leaving the browser tab open. Try Save and observe the sign-in
   prompt. Sign in inline as the same user, confirm the draft is still in
   the editor and save it. The automated browser test uses explicit session
   revocation to reach the same 401 path.
5. Show an authenticated request, its ETag and a 404 for a second account
   looking up the original account’s record. Show missing CSRF as 403. Use
   placeholders when discussing cookies and tokens. Show results from
   `test_process_crash_before_and_after_commit` and follow the recovery
   commands once with a separate candidate database.
6. Walk through the `let` trace above and show the source-to-result path
   via RPC. Explain why a CRUD request stores text while a run request sends
   a source snapshot to LAMBDA3.

## Limits and next improvement

The app has a small local blocklist and address-based throttling. A shared
address can share a rate limit, and the limits reset at restart. Accounts
have no identity verification, password reset, MFA, or self-service
deletion. The worker has an execution deadline but no explicit child memory
limit. A next improvement would add a per-worker memory bound and test it
against representative programs, so one expensive expression has a bounded
impact on the application.
