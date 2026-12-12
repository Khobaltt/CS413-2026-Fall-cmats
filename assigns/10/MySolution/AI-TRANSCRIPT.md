# AI transcript

## Tools

OpenAI ChatGPT/Codex was used to create the implementation, tests, and documentation. 
The AI was given access to my program requirements, source code, and the code I wrote. 
No other person's code, accounts, or repository, was used.

## Important prompts

1. "Summarize this assignment. Create a detailed, step-by-step checklist to complete it. Also, create a list of all project requirements. Then, make a list of files I will need to include in my submission and explain the functionality of each one."
2. "Write a draft for `<file_name/method_name>`. Explain the functionality of each block of code."
3. "Verify that `<method_name>` functions correctly. Write a few test cases for me to run locally and their expected output."

## AI suggestions

- Build on the Assign09 REST API and studio, and reuse the Assign07 LAMBDA3 service to run saved test cases.
- Normalize passwords with Unicode NFC before hashing them with Argon2id, and use the same login error for unknown usernames and incorrect passwords.
- Use server-side sessions with HttpOnly cookies, validate the request origin and CSRF token on writes, and scope database queries to the signed-in account.
- Store accounts and saved work in SQLite. Test recovery by interrupting a write immediately before and after a commit, and verify that backups can be restored.
- Use Playwright with Chromium to verify that a user can register, save and reopen a program, run LAMBDA3 test cases, and recover an unsaved draft after signing in again.

## How generated output was reviewed and tested

Most of the assignment was outlined or written by AI and verified by me. I checked that each class, method, function, etc. that the AI suggested made sense and worked with each other. 

Much of the test scripts were written by AI. I checked whatever code the AI wrote myself and wrote smaller tests by hand to verify its work. I also had AI write tests for its own code, which I looked over as well. 

## Verification by Codex

Codex ran the HTTP, security, recovery and RPC tests and the Chromium
integration test. The tests exercised the real Argon2id and LAMBDA3 code.
The persistence tests interrupted a separate process immediately before
and after a real SQLite commit, then restarted the service and checked
the resulting state. I also ran all tests locally and reached the same results. 