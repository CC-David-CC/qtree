// Exercise the real Hello launcher and Desk in a disposable home.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { mkdtempSync, rmSync } = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { chromium } = require("playwright-core");

async function smoke() {
  const home = mkdtempSync(join(tmpdir(), "qtree-hello-"));
  const server = spawn("python3", [join(__dirname, "start.py"), "--no-open"], {
    env: { HOME: home, PATH: process.env.PATH, GIT_CONFIG_NOSYSTEM: "1" },
    stdio: ["ignore", "pipe", "inherit"],
  });
  const exit = once(server, "exit");
  let browser;
  try {
    const [chunk] = await Promise.race([
      once(server.stdout, "data"),
      exit.then(() => {
        throw Error("Launcher stopped");
      }),
      new Promise((_, reject) =>
        setTimeout(() => reject(Error("Launcher timed out")), 20000).unref(),
      ),
    ]);
    const url = chunk.toString().trim();
    assert.ok(/^http:\/\/127\.0\.0\.1:\d+\/#[a-zA-Z0-9_-]+$/.test(url));
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM || "chromium",
    });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.name));
    const click = async (name) => {
      await page.getByRole("button", { name, exact: true }).first().click();
      await page.waitForFunction(
        () => !document.body.hasAttribute("aria-busy"),
      );
    };
    const file = join(home, "Projects/qtree-lessons/practice/hello/hello.py");
    await page.goto(url);
    await click("hello.py");
    assert.ok((await page.innerText("#panel")).includes(file));
    assert.match(await page.innerText("#panel"), /print\("Helo"\)/);
    await click("Jobs");
    await click("New job");
    await click("Fix a bug");
    await page.fill("#brief", "Fix the spelling");
    await page.fill(".before", "Helo");
    await page.fill(".after", "Hello");
    await click("Preview job");
    assert.match(await page.innerText("#modal"), /0 CC charged/);
    await click("Approve and run");
    await page.getByText("verified", { exact: true }).first().waitFor();
    assert.match(await page.innerText("#modal"), /Checks · 2 of 2 passed/);
    await click("View source");
    await click("hello.py");
    assert.match(await page.innerText("#panel"), /print\("Hello"\)/);
    assert.ok(!(await page.innerText("#panel")).includes(file));
    await click("Source");
    await click("hello.py");
    assert.match(await page.innerText("#panel"), /print\("Helo"\)/);
    await click("Files");
    server.kill("SIGINT");
    await exit;
    await click("hello.py");
    assert.equal(await page.innerText("#stamp"), "Disconnected");
    assert.ok(await page.isVisible("#connection"));
    assert.match(await page.innerText("#connection"), /new window/);
    assert.deepEqual(errors, []);
    console.log(
      "Passed: local file, tested repair, unchanged original and disconnection",
    );
  } finally {
    if (server.exitCode === null) server.kill("SIGINT");
    if (browser) await browser.close();
    await exit;
    rmSync(home, { recursive: true, force: true });
  }
}

smoke().catch((e) => {
  // Errors from page.goto can contain the private session URL.
  console.error(
    "Hello Desk check failed",
    e.name,
    e.stack.split("\n").find((line) => line.includes("desk-smoke.cjs:")),
  );
  process.exitCode = 1;
});
