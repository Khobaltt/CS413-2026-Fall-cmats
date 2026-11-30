# LAMBDA-studio storage service

Save named LAMBDA programs and reusable test collections in a local
in-memory service. Saved entries survive browser reloads while the service
is running. Restarting the storage service clears all records and cursors.
Run one storage process so every browser request reaches the same data.

## Setup

Use Python 3.12 or later and Flask 3.1.3. The tests for the studio also need
Node.js 22 or later and npm. Run these commands from `MySolution/`.

```sh
python3 -m venv ../lambda-studio-venv
source ../lambda-studio-venv/bin/activate
python3 -m pip install -r requirements.txt
```

In one terminal, start the Assign07 service. Its original service and
runtime files from the supplied Assign07 solution are included in
`lambda07/`.

```sh
python3 lambda07/app.py
```

In a second terminal, activate the same virtual environment and start the
storage and studio server.

```sh
source ../lambda-studio-venv/bin/activate
python3 app.py
```

Open [LAMBDA-studio](http://127.0.0.1:9000/). The REST API starts at
`http://127.0.0.1:9000/api/v1`. The studio forwards interpretation requests
to `http://127.0.0.1:8000/rpc` by default. Set the storage server's
`LAMBDA_RPC_URL` environment variable to use another running Assign07
endpoint. The REST storage API works independently of Assign07.

## Architecture

The browser uses a storage adapter for URLs, JSON, pagination, and ETags.
The REST routes validate HTTP inputs. The database service enforces
uniqueness, capacity, and revisions under the store's lock. Record
replacements keep stored pagination snapshots intact.

```mermaid
flowchart LR
    UI["Browser studio"] <-->|"saved records"| Adapter["Storage adapter"]
    Adapter <-->|"HTTP JSON and ETags"| API["Versioned REST API"]
    API <-->|"atomic operations"| Store["In-memory store"]
    UI <-->|"test snapshots and results"| Proxy["Studio interpretation route"]
    Proxy <-->|"JSON-RPC"| Lambda["Assign07 LAMBDA3 service"]
```

A collection run captures the saved case IDs, source, names, and
expectations at the moment it starts. Its results keep that revision and
source even if the user edits a case while the run is in progress.

## REST example

```sh
curl http://127.0.0.1:9000/api/v1/health
curl -i -X POST http://127.0.0.1:9000/api/v1/programs \
  -H 'Content-Type: application/json' \
  --data '{"name":"Arithmetic","source":"6 * 7"}'
curl 'http://127.0.0.1:9000/api/v1/programs?limit=50'
```

Use the returned ID and ETag for conditional writes. See [API.md](API.md)
for update, delete, conflict, and validation examples and
[openapi.json](openapi.json) for schemas.

The API allows 100 total programs, collections, and cases combined, 25
cases per collection, and 100 items per page (default 50). Each source and
expected value may occupy up to 16,384 UTF-8 bytes. Names may contain up to
120 characters after trimming and descriptions up to 2,000 characters.
HTTP bodies are limited to 524,288 bytes. Up to 64 distinct multi-page
snapshots remain available until restart.

## Studio walkthrough

1. Create a program named **Arithmetic** with source `6 * 7`. Save it,
   reload the tab, select the program, and click **Open**.
2. Open the same program in two tabs. Save `7 * 7` in the first tab and
   attempt to save `8 * 8` in the second. The second tab shows a conflict
   and keeps its edits visible. Use **Reload server copy** to load `7 * 7`.
3. Save a collection named **Smoke tests**. Add these cases, clicking **New**
   in the **Test cases** section before each new case after the first.

| Name | Source snapshot | Expected outcome |
| --- | --- | --- |
| Arithmetic | `6 * 7` | Formatted value `42` |
| Syntax | `@` | Syntax error |
| Typecheck | `1 + true` | Type error |

4. Click **Reload server copy** for the collection, then **Run saved cases**.
   Expect three passes. Expand each result to see the exact source run.
5. To check failure handling, add a case with source `1 / 0` and expectation
   **Type error**. This case fails and the other cases still run.

## Automated checks

From `MySolution/`, with the Python environment active, run the tests.
The studio suite starts both services on available loopback ports and
stops them afterward. It uses jsdom to run the actual studio modules in
separate document contexts and sends real HTTP requests to the two services.

```sh
python3 -m pip install -r requirements-test.txt
python3 -m unittest discover -s tests -v
npm ci
npm test
```

Set `PYTHON` to a Python executable if the studio suite should use a
different interpreter. See [TESTING.md](TESTING.md) for test coverage and
observed results.
