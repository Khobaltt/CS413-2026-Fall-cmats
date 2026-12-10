const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { after, before, test } = require("node:test");
const { SourceTextModule } = require("node:vm");
const { setTimeout: pause } = require("node:timers/promises");
const { JSDOM } = require("jsdom");

const solution = path.resolve(__dirname, "..");
const python = process.env.PYTHON || "python3";
const children = [];
let studio;

async function serve(cwd, env = {}) {
    const launch = [
        "from werkzeug.serving import make_server",
        "from app import create_app",
        'server = make_server("127.0.0.1", 0, create_app(), threaded=True)',
        'print(f"READY {server.server_port}", flush=True)',
        "server.serve_forever()",
    ].join("\n");
    const child = spawn(python, ["-B", "-u", "-c", launch], {
        cwd, env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "pipe"],
    });
    children.push(child);
    let log = "";
    child.stderr.on("data", (data) => { log = (log + data).slice(-8192); });
    return new Promise((resolve, reject) => {
        const lines = createInterface({ input: child.stdout });
        const timer = setTimeout(() => reject(new Error(`Server startup timed out\n${log}`)), 8000);
        child.once("error", (error) => {
            clearTimeout(timer);
            reject(error);
        });
        child.once("exit", (code) => {
            clearTimeout(timer);
            reject(new Error(`Server stopped (${code})\n${log}`));
        });
        lines.on("line", (line) => {
            const match = /^READY (\d+)$/.exec(line);
            if (match) {
                clearTimeout(timer);
                resolve(`http://127.0.0.1:${match[1]}`);
            }
        });
    });
}

before(async () => {
    const rpc = await serve(path.join(solution, "lambda07"));
    studio = await serve(solution, { LAMBDA_RPC_URL: `${rpc}/rpc` });
});

after(() => {
    for (const child of children) child.kill();
});

async function openStudio(testContext, beforeFetch = async () => {}) {
    const page = await fetch(studio);
    assert.equal(page.status, 200);
    const dom = new JSDOM(await page.text(), { url: studio, runScripts: "outside-only" });
    testContext.after(() => dom.window.close());
    dom.window.confirm = () => true;
    dom.window.structuredClone = structuredClone;
    dom.window.AbortSignal = AbortSignal;
    dom.window.fetch = async (relative, options) => {
        await beforeFetch(relative);
        return fetch(new URL(relative, studio), options);
    };

    // load the same module files the browser receives, in a fresh document context
    const modules = new Map();
    async function load(url) {
        if (modules.has(url)) return modules.get(url);
        const reply = await fetch(url);
        assert.equal(reply.status, 200);
        const module = new SourceTextModule(await reply.text(), {
            context: dom.getInternalVMContext(), identifier: url,
        });
        modules.set(url, module);
        return module;
    }
    const entry = dom.window.document.querySelector('script[type="module"]').src;
    const main = await load(entry);
    await main.link((relative, parent) => load(new URL(relative, parent.identifier).href));
    await main.evaluate();
    return dom.window.document;
}

const field = (document, kind, name) => document.querySelector(`#${kind}-form [name="${name}"]`);
const get = (document, id) => document.getElementById(id);
const click = (document, id) => get(document, id).click();

async function waitFor(condition, label) {
    const stop = Date.now() + 8000;
    while (Date.now() < stop) {
        if (condition()) return;
        await pause(20);
    }
    assert.fail(`Timed out waiting for ${label}`);
}

async function ready(document, kind) {
    await waitFor(() => !get(document, `${kind}-controls`).disabled, `${kind} controls`);
}

async function text(document, id, expected) {
    const element = get(document, id);
    const matches = typeof expected === "string"
        ? () => element.textContent === expected
        : () => expected.test(element.textContent);
    await waitFor(matches, `${id} to show ${expected} (latest: ${element.textContent})`);
}

function input(element, value, type = "input") {
    element.value = value;
    element.dispatchEvent(new element.ownerDocument.defaultView.Event(type, { bubbles: true }));
}

function submit(document, kind) {
    get(document, `${kind}-form`).querySelector("button.primary").click();
}

function openSaved(document, kind, name) {
    const list = get(document, `${kind}-list`);
    const selected = [...list.options].find((option) => option.textContent === name);
    assert.ok(selected, `missing option ${name}`);
    input(list, selected.value, "change");
    click(document, `${kind}-open`);
    return selected.value;
}

test("program saves across separate studio documents and stale edits can reload", async (t) => {
    const first = await openStudio(t);
    assert.match(first.querySelector(".memory-note").textContent, /cleared when the storage service stops/);
    await ready(first, "program");
    input(field(first, "program", "name"), "Squares");
    input(field(first, "program", "source"), "6 * 7");
    await text(first, "program-state", "Unsaved edits");
    submit(first, "program");
    await text(first, "program-feedback", "Saved.");
    assert.equal(field(first, "program", "source").value, "6 * 7");

    const next = await openStudio(t);
    await ready(next, "program");
    const id = openSaved(next, "program", "Squares");
    await text(next, "program-feedback", "Loaded the server copy.");
    assert.equal(field(next, "program", "source").value, "6 * 7");
    input(field(next, "program", "source"), "7 * 7");
    submit(next, "program");
    await text(next, "program-feedback", "Saved.");

    input(field(first, "program", "source"), "8 * 8");
    submit(first, "program");
    await text(first, "program-feedback", /Save conflict.*revision 2/);
    await text(first, "program-state", "Unsaved edits");
    assert.equal(field(first, "program", "source").value, "8 * 8");
    const response = await fetch(`${studio}/api/v1/programs/${id}`);
    assert.equal((await response.json()).program.source, "7 * 7");
    click(first, "program-reload");
    await text(first, "program-feedback", "Loaded the server copy.");
    assert.equal(field(first, "program", "source").value, "7 * 7");
});

async function addCase(document, name, source, kind, value) {
    click(document, "case-new");
    input(field(document, "case", "name"), name);
    input(field(document, "case", "source"), source);
    input(field(document, "case", "kind"), kind);
    if (kind === "value") input(field(document, "case", "value"), value);
    submit(document, "case");
    await text(document, "collection-feedback", "Case saved.");
}

test("collections run real LAMBDA3 cases and retain the run snapshot during edits", async (t) => {
    let release;
    const edited = new Promise((resolve) => { release = resolve; });
    const document = await openStudio(t, async (url) => {
        if (url === "/studio/interpret") await edited;
    });
    await ready(document, "collection");
    input(field(document, "collection", "name"), "Studio checks");
    submit(document, "collection");
    await text(document, "collection-feedback", "Saved.");
    await addCase(document, "Runtime error", "1 / 0", "type");
    await addCase(document, "Arithmetic", "6 * 7", "value", "42");
    await addCase(document, "Syntax", "@", "syntax");
    await addCase(document, "Typecheck", "1 + true", "type");
    await addCase(document, "Temporary", "1", "value", "1");
    click(document, "case-delete");
    await text(document, "collection-feedback", "Case deleted.");
    click(document, "collection-reload");
    await text(document, "collection-feedback", "Loaded the server copy.");
    assert.deepEqual([...get(document, "case-list").options].map((item) => item.textContent),
                     ["Select an entry", "Runtime error", "Arithmetic", "Syntax", "Typecheck"]);

    const arithmeticId = openSaved(document, "case", "Arithmetic");
    assert.equal(field(document, "case", "source").value, "6 * 7");

    // delay the first real request until the saved case is edited
    try {
        click(document, "run");
        await text(document, "run-summary", "Running Studio checks · revision 7…");
        input(field(document, "case", "name"), "Edited arithmetic");
        input(field(document, "case", "source"), "7 * 7");
        input(field(document, "case", "value"), "49");
        submit(document, "case");
        await text(document, "collection-feedback", "Case saved.");
    } finally {
        release();
    }

    await text(document, "run-summary", "Studio checks · revision 7 · 3 of 4 passed");
    const rows = [...document.querySelectorAll("#results li")];
    assert.deepEqual(rows.map((row) => row.querySelector("strong").textContent),
                     ["Fail", "Pass", "Pass", "Pass"]);
    assert.equal(rows[1].dataset.caseId, arithmeticId);
    assert.match(rows[1].textContent, /Pass · Arithmetic\. Expected "42"\. Observed "42"/);
    assert.equal(rows[1].querySelector("pre").textContent, "6 * 7");
    assert.match(rows[2].textContent, /Observed syntax error/);
    assert.match(rows[3].textContent, /Observed type error/);
    assert.equal(field(document, "case", "source").value, "7 * 7");
});
