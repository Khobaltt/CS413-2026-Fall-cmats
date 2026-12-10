# LAMBDA3 JSON-RPC

Send UTF-8 JSON with `Content-Type: application/json` to `POST /rpc`.
This endpoint handles source evaluation and compilation independently of
the library. It does not read accounts, cookies, or saved records, and it
offers no CORS access. The studio sends requests with cookies omitted.

A request contains `"jsonrpc":"2.0"`, a method string, and a `params` object
with the exact keys in the table. An optional `id` is a string, finite JSON
number, or null. An absent `id` makes a valid request a notification.
Responses echo the ID and contain either `result` or `error`
(`code`, `message`, optional `data`). Requests with no replies return HTTP
204. Replies carrying RPC results or errors return 200. Wrong media type
returns 415 and an oversized body returns 413.

| Method | Required params | Result |
| --- | --- | --- |
| `service.health` | Empty object | `{"status":"ok","version":"1.0"}` |
| `lambda.typecheck` | `source` | `{"type":"<FORMATTED_TYPE>"}` |
| `lambda.interpret` | `source` | `{"type":"<FORMATTED_TYPE>","value":"<FORMATTED_VALUE>"}` |
| `lambda.compile` | `source`, `target` (`python` or `javascript`) | `{"target":"<TARGET>","code":"<GENERATED_SOURCE>"}` |

The body limit is 1,048,576 bytes. Batches accept one to eight entries and
run sequentially. Source must be a nonblank string up to 16,384 UTF-8 bytes.
A source call has a two-second deadline including child startup, parse, type
check, evaluation or compilation, result formatting, and the result write.
Two simultaneous source calls are permitted. Encoded worker result documents
are limited to 262,144 bytes. These are local demonstration limits. The
worker is not an operating-system sandbox and has no explicit memory limit.

| Code | Meaning |
| --- | --- |
| -32700 | Malformed JSON |
| -32600 | Invalid request or batch |
| -32601 | Unknown method |
| -32602 | Invalid parameters |
| -32603 | Internal error |
| -32010 | Syntax failure, `data.kind: "syntax"` |
| -32011 | Static type failure, `data.kind: "type"` |
| -32012 | Execution timeout |
| -32013 | Result too large |
| -32014 | Execution capacity reached |

```json
{"jsonrpc":"2.0","id":1,"method":"lambda.interpret","params":{"source":"6 * 7"}}
```

```json
{"jsonrpc":"2.0","id":1,"result":{"type":"sint","value":"42"}}
```

`true + 1` sent through the same method returns error `-32011` with
`"kind":"type"` in `error.data`. A case expecting a type error passes only on
that category. A syntax expectation matches `-32010` and `"kind":"syntax"`.
