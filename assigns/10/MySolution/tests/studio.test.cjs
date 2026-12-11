const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const { mkdtemp, rm } = require("node:fs/promises");
const { tmpdir } = require("node:os");
const path = require("node:path");
const { createServer } = require("node:net");
const { once } = require("node:events");
const { test } = require("node:test");
const { chromium } = require("playwright");

async function localOrigin() {
    const server = createServer();
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    const port = server.address().port;
    await new Promise((resolve) => server.close(resolve));
    return { port, origin: `http://127.0.0.1:${port}` };
}

test("register, save and reload, run value and error cases, resume draft after 401", { timeout: 45000 }, async (t) => {
    const scratch = await mkdtemp(path.join(tmpdir(), "lambda-studio-"));
    const { port, origin } = await localOrigin();
    const processHandle = spawn(process.env.LAMBDA_TEST_PYTHON ?? "python", [
        "-c", `from app import create_app; create_app().run(host="127.0.0.1", port=${port}, use_reloader=False)`,
    ], {
        cwd: path.resolve(__dirname, ".."),
        env: { ...process.env, LAMBDA_DB: path.join(scratch, "studio.sqlite3"), LAMBDA_ORIGIN: origin },
        stdio: "ignore",
    });
    t.after(async () => {
        if (processHandle.pid && processHandle.exitCode === null && processHandle.signalCode === null) {
            const exited = once(processHandle, "exit");
            processHandle.kill();
            await exited;
        }
        await rm(scratch, { recursive: true, force: true });
    });
    const browser = await chromium.launch({ executablePath: process.env.LAMBDA_CHROMIUM || undefined });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const password = randomBytes(24).toString("base64url");
    const credentials = { username: "studio-user", password };
    let ready = false;
    for (let i = 0; i < 50; i++) {
        try { if ((await fetch(origin + "/api/v1/health")).ok) { ready = true; break; } } catch {}
        await new Promise((resolve) => setTimeout(resolve, 100));
    }
    assert.ok(ready, "Application started");
    await page.goto(origin + "/register");
    await page.locator("[name=username]").fill(credentials.username);
    await page.locator("[name=password]").fill(password);
    await page.getByRole("button", { name: "Register" }).click();
    await page.getByText("If those details were eligible", { exact: false }).waitFor();
    await page.getByRole("link", { name: "Sign in" }).click();
    await page.locator("[name=username]").fill(credentials.username);
    await page.locator("[name=password]").fill(password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.getByText("Signed in as studio-user").waitFor();
    assert.equal(await page.evaluate(() => document.cookie), "");

    const program = page.locator("#program-form");
    await program.locator("[name=name]").fill("Six times seven");
    await program.locator("[name=source]").fill("6 * 7");
    await program.getByRole("button", { name: "Save program" }).click();
    await page.locator("#program-feedback").getByText("Saved.").waitFor();
    await page.reload();
    await page.waitForFunction(() => document.querySelector("#program-list").options.length === 2);
    await page.locator("#program-list").selectOption({ label: "Six times seven" });
    await page.locator("#program-open").click();
    await page.getByText("Loaded the server copy.").waitFor();
    assert.equal(await program.locator("[name=source]").inputValue(), "6 * 7");

    await page.locator("#collection-form [name=name]").fill("Browser checks");
    await page.getByRole("button", { name: "Save collection" }).click();
    const testCase = page.locator("#case-form");
    await testCase.locator("[name=name]").fill("Value");
    await testCase.locator("[name=source]").fill("6 * 7");
    await testCase.locator("[name=value]").fill("42");
    await testCase.getByRole("button", { name: "Save case" }).click();
    await page.getByText("Case saved.").waitFor();
    await page.locator("#case-new").click();
    await testCase.locator("[name=name]").fill("Type error");
    await testCase.locator("[name=source]").fill("true + 1");
    await testCase.locator("[name=kind]").selectOption("type");
    await testCase.getByRole("button", { name: "Save case" }).click();
    await page.getByText("Case saved.").waitFor();
    // Let the real RPC execute, then hold its first reply while we edit the saved case.
    let markFetched;
    let releaseReply;
    const fetched = new Promise((resolve) => { markFetched = resolve; });
    const released = new Promise((resolve) => { releaseReply = resolve; });
    await page.route("**/rpc", async (route) => {
        const response = await route.fetch();
        markFetched();
        await released;
        await route.fulfill({ response });
    }, { times: 1 });
    try {
        await page.getByRole("button", { name: "Run saved cases" }).click();
        await fetched;
        await testCase.locator("[name=source]").fill("false + 2");
        await testCase.getByRole("button", { name: "Save case" }).click();
        await page.getByText("Case saved.").waitFor();
    } finally {
        releaseReply();
    }
    await page.getByText("2 of 2 passed", { exact: false }).waitFor();
    const results = await page.locator("#results li").evaluateAll((rows) =>
        rows.map((row) => ({ id: row.dataset.caseId, pass: row.dataset.pass, source: row.querySelector("pre").textContent })));
    assert.equal(new Set(results.map(({ id }) => id)).size, 2);
    assert.deepEqual(results.map(({ pass, source }) => [pass, source]),
        [["true", "6 * 7"], ["true", "true + 1"]]);

    await program.locator("[name=source]").fill("7 * 7");
    await page.getByText("Unsaved edits").waitFor();
    // Revoke the live session over HTTP without navigating away from the editor.
    const revoked = await page.evaluate(async () => {
        const token = await fetch("/api/v1/auth/csrf", { headers: { "X-CSRF-Bootstrap": "1" } }).then((r) => r.json());
        return (await fetch("/api/v1/auth/logout", { method: "POST", headers: { "X-CSRF-Token": token.csrf_token } })).status;
    });
    assert.equal(revoked, 204);
    await program.getByRole("button", { name: "Save program" }).click();
    await page.getByText("Your session ended.", { exact: false }).waitFor();
    await page.locator("#inline-signin [name=username]").fill(credentials.username);
    await page.locator("#inline-signin [name=password]").fill(password);
    await page.locator("#inline-signin button").click();
    await page.getByText("Signed in as studio-user").waitFor();
    assert.equal(await program.locator("[name=source]").inputValue(), "7 * 7");
    await program.getByRole("button", { name: "Save program" }).click();
    await page.locator("#program-feedback").getByText("Saved.").waitFor();
    await page.locator("#program-reload").click();
    await page.getByText("Loaded the server copy.").waitFor();
    assert.equal(await program.locator("[name=source]").inputValue(), "7 * 7");
});
