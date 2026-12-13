# Password-authenticated LAMBDA-studio

LAMBDA-studio saves programs and ordered test cases per account, then runs
selected cases through a separate LAMBDA3 JSON-RPC endpoint. SQLite retains
committed records across restarts. Follow the [live walkthrough](EXPLANATION.md#live-walkthrough) after setup.

## Setup

From `MySolution/` on Python 3.12+ and SQLite 3.37+:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [the studio](http://127.0.0.1:9000/). Register at
[the registration page](http://127.0.0.1:9000/register), then sign in through
[the sign-in page](http://127.0.0.1:9000/signin) or the studio’s inline form.
A new account is empty. The [versioned API](API.md) and
[public RPC endpoint](Assig07/RPC.md) share this origin. The health endpoint
is `GET /api/v1/health`. The local server listens on `127.0.0.1:9000`, with
the debugger and reloader off. Its default access logger is disabled.

| Variable | Default | Purpose |
| --- | --- | --- |
| `LAMBDA_DB` | `instance/library.sqlite3` | SQLite path. Use a private directory on a local filesystem. |
| `LAMBDA_ORIGIN` | `http://127.0.0.1:9000` | Exactly one origin, including port when applicable. The host must match requests. |
| `LAMBDA_TEST_PYTHON` | `python` | Optional Python executable for the browser test. |
| `LAMBDA_CHROMIUM` | Playwright-installed Chromium | Optional executable path for the browser test. |

Same-origin operation needs no CORS. The classroom command uses loopback
HTTP so the local cookies omit Secure on that interface. HTTPS origins
require Secure and use `__Host-` cookie names. The classroom command does
not configure TLS or a public listener.

## Account and password policy

Usernames accept 3–32 ASCII letters, digits, underscores, and hyphens, starting
with a letter or digit. Whitespace around the handle is trimmed and the
username is stored lowercase. A random immutable ID owns records. Registering
an available username and registering a duplicate both return the same 202
acknowledgement after policy validation. The UI then invites the user to
sign in. Unknown and incorrect credentials get the same login error.

Passwords accept 15–256 Unicode code points, including spaces and printable
Unicode. NFC is applied before hashing and verification. Control characters
and invalid Unicode are rejected. Passwords may be pasted or autofilled.
The small classroom blocklist in `auth/passwords.py` rejects, case
insensitively, the following common and context-specific values.

- `123456789012345`, `1234567890123456`, `passwordpassword`, `password12345678`
- `qwertyuiopasdfgh`, `letmeinletmeinletmein`, `correct horse battery staple`
- `lambda-studio123`, `lambdastudio123`, `lambdastudio2026`, `bostonuniversity`
- The username, and the username followed by `123` or `2026`, when these pass the length check

Argon2id uses 19 MiB (19,456 KiB), two passes and one lane, with fresh salts.
Encoded verifiers carry algorithm, salt and work parameters. Verifiers that
pass with older supported settings are rehashed on login. Verification is
delegated to argon2-cffi, including the dummy verification for missing accounts.
The median of 11 local iterations on Python 3.12.16 was **22.4 ms** per hash
and **22.8 ms** per verify. To remeasure with the included configuration:

```bash
python -m timeit -r 11 -n 1 -s 'from auth.passwords import HASHER' 'HASHER.hash("benchmark input only")'
python -m timeit -r 11 -n 1 -s 'from auth.passwords import HASHER; p="benchmark input only"; h=HASHER.hash(p)' 'HASHER.verify(h,p)'
```

The commands report the fastest repeat. Argon2id settings follow the
[OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).

Attempt windows are 60 seconds, with independent counters per operation.
Each operation uses both a client-address key and an identity-plus-address
key. Registration allows 4 attempts per handle/address or 16 per address.
Login allows 5 or 24. Password change allows 5 per account/address or 16 per
address. Both successes and failures count. Rejected attempts do not extend
the timer. Other addresses have independent windows, and shared networks
can share a limit. The app reads the socket address and ignores forwarded
client headers. Counters reset at restart.

## Session behavior

Opaque session IDs have 256 bits from Python’s `secrets` module. Only SHA-256
verifiers and account/timing metadata live in server memory. Idle sessions
expire after 30 minutes, with a maximum age of 12 hours. Each sign-in rotates
the cookie. Logout revokes it, and password change revokes other sessions
and rotates the current one. Restart discards sessions, CSRF signing state,
throttle counters, and cursors. Sign in again after restart. CSRF details
and cookie attributes are in [the API contract](API.md).

A studio tab keeps unsaved edits in its current form fields after a 401.
Sign in inline as the same account, then retry the save. Reloading the page
loses in-memory drafts, and switching accounts clears the previous account’s
workspace after confirmation when edits are pending.

## Data, backups and recovery

The schema initializes atomically on an empty database and records an
application ID and schema version 1. Startup rejects an unrelated or unknown
schema. Future versions would need an explicit migration transaction. The
old Assign09 in-memory store has no database file to migrate.

Every SQLite connection enables foreign keys and `synchronous=FULL`.
SQLite uses WAL and a five-second busy timeout. Each mutation reserves a
write transaction before checking ownership, revision and capacity. It
commits the finished record before the API sends success. Cases are ordered
documents stored with their collection, so a case mutation and a revision
increment commit together. See the SQLite documentation for [WAL
synchronization](https://sqlite.org/pragma.html#pragma_synchronous) and
[online backup](https://www.sqlite.org/backup.html).

Create an online backup in a separate private directory. Use a new filename
on every backup.

```bash
mkdir -m 700 -p ../lambda-backups
python recovery.py backup instance/library.sqlite3 ../lambda-backups/snapshot.sqlite3
python recovery.py check ../lambda-backups/snapshot.sqlite3
```

For recovery, stop the service first. Inspect the backup and restore into a
separate candidate database before replacing live data.

```bash
python recovery.py check ../lambda-backups/snapshot.sqlite3
python recovery.py restore ../lambda-backups/snapshot.sqlite3 ../lambda-backups/candidate.sqlite3 --offline
python recovery.py check ../lambda-backups/candidate.sqlite3
python recovery.py restore ../lambda-backups/candidate.sqlite3 instance/library.sqlite3 --offline
python recovery.py check instance/library.sqlite3
python app.py
```

If you set `LAMBDA_DB`, use that path in place of the default in these
commands. The CLI checks application and schema version, integrity and
foreign keys. It copies a validated SQLite snapshot and handles journal
state through SQLite. Keep live and backup files on private local storage.
New databases and backups are mode 0600 on systems that honor POSIX modes.
Backups contain password verifiers and account data and therefore require
restricted access. They contain no deployment keys, environment files, or
session material. A restore can roll back account and password changes made
after that snapshot. Sessions from before recovery are discarded because
recovery is offline and the service starts with empty session state.

## Tests

```bash
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
npm ci
npx playwright install chromium
npm test
```

Use Node.js 18+ for the browser runner. The test command starts an isolated
application and browser. See [TESTING.md](TESTING.md) for runtime details
and the requirement-to-test mapping.

## Scope and retention

This application provides local username/password accounts. Email verification,
password reset, identity proofing, external account recovery, MFA, account
deletion, and production operations are outside scope. Records are retained
until an owner deletes them in the studio or the operator retires the entire
local store. Deletions in live data remain in previously captured backups
until those backups are retired. The operator manages backup retention.
The bounded LAMBDA3 worker is suitable for the required local demonstration
and does not provide strong isolation for hosting untrusted workloads publicly.

## Presentation

The video presentation can be found here: https://drive.google.com/file/d/1QH9jKvdxNdEA6rBCGOo6-CSiBsf1i07O/view?usp=sharing