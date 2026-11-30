# AI transcript

## Tools

OpenAI ChatGPT/Codex was used to create the implementation, tests, and documentation. 
The AI was given access to my program requirements, source code, and the code I wrote. 
No other person's code, accounts, or repository, was used.

## Important prompts

1. "Summarize this assignment. Create a step-by-step checklist to complete it. Make a checklist of all project requirements. Make a list of files I will need to include in my submission and explain the functionality of each one."
2. "Write a draft for `<file_name/method_name>`. Explain the functionality of each block of code."
3. "Verify that `<method_name>` functions correctly. Write a few test cases and their expected output."

## AI suggestions

- Separate the HTTP routes, request validation, database rules, and in-memory storage. Store each test case’s LAMBDA source as a snapshot so editing or deleting a saved program leaves existing tests unchanged.
- Use ETag and If-Match to prevent stale edits from overwriting newer saves. Hold the same lock during the revision check and the write, and test that exactly one of two concurrent updates using the same revision succeeds.
- Capture the ordered records when the first page is requested and use opaque cursors to retrieve later pages from that snapshot. Test that updates, deletions, and additions between page requests leave the original results intact.
- Keep REST calls in a studio storage adapter, and send saved test cases to the real Assign07 LAMBDA3 service. Associate each result with its case ID and source snapshot, compare it with the stored expectation, and continue running the remaining cases after a failure.

## How generated output was reviewed and tested

Most of the assignment was outlined or written by AI but verified by me. I checked that each class, method, function, etc. that the AI suggested made sense and worked with each other. 

Much of the test scripts were written by AI. I checked whatever code the AI wrote myself and wrote smaller tests by hand to verify its work. I also had AI write tests for its own code, which I looked over as well. 