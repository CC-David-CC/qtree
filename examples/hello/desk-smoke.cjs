// Exercise the real Hello launcher and Desk in a disposable home.
const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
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
    const practice = join(home, "Projects/qtree-lessons/practice");
    const file = join(practice, "hello/hello.py");
    const env = {
      HOME: home,
      PATH: process.env.PATH,
      GIT_CONFIG_NOSYSTEM: "1",
      QTREE_CONFIG: join(__dirname, "practice.toml"),
      XDG_STATE_HOME: join(practice, ".state"),
    };
    const qtree = (...args) =>
      execFileSync(join(__dirname, "../../qtree"), args, {
        env,
        encoding: "utf8",
      });
    const list = () => JSON.parse(qtree("code", "--project", "hello", "list"));
    await page.goto(url);
    await page.locator("#starter button").waitFor();
    // Simulate another project being registered while the window is open.
    execFileSync(
      "git",
      [
        "clone",
        "--quiet",
        "--no-local",
        join(practice, "hello"),
        join(practice, "other"),
      ],
      { env },
    );
    qtree(
      "project",
      "add",
      "other",
      "--repo",
      join(practice, "other"),
      "--path",
      "hello.py",
    );
    await click("Refresh");
    assert.equal(await page.inputValue("#project"), "hello");
    await page.selectOption("#project", "other");
    await page.getByRole("button", { name: "Open hello" }).waitFor();
    assert.equal(
      await page.getByRole("button", { name: "Fix the spelling" }).count(),
      0,
    );
    await click("Open hello");
    assert.equal(await page.inputValue("#project"), "hello");
    await click("hello.py");
    assert.ok((await page.innerText("#panel")).includes(file));
    assert.match(await page.innerText("#panel"), /print\("Helo"\)/);
    await click("Jobs");
    await click("New job");
    assert.equal(
      await page
        .getByRole("button", { name: "Fix a bug" })
        .getAttribute("aria-pressed"),
      "true",
    );
    await page.fill("#brief", "Fix the spelling");
    await page.fill(".before", "Helo");
    await page.fill(".after", "Hello");
    if (process.argv.includes("--manual")) {
      await click("Preview job");
    } else {
      await click("Cancel");
      assert.deepEqual(list(), []);
      await page.setViewportSize({ width: 390, height: 820 });
      await click("Fix the spelling");
      assert.equal(await page.innerText("#modal-title"), "Review change");
      assert.ok(
        await page.evaluate(
          () =>
            document.documentElement.scrollWidth <= innerWidth &&
            document.querySelector("dialog").scrollWidth <=
              document.querySelector("dialog").clientWidth + 1,
        ),
      );
      const first = list()[0];
      assert.equal(first.state, "preview");
      await page.keyboard.press("Escape");
      await click("Review preview");
      await click("Discard preview");
      assert.equal(list()[0].state, "cancelled");
      await page.reload();
      await page.setViewportSize({ width: 1050, height: 940 });
      await page.getByRole("button", { name: "Fix the spelling" }).dblclick();
      await page.getByRole("button", { name: "Approve and run" }).waitFor();
      assert.equal(list().length, 2);
      assert.equal(list()[0].state, "preview");
      assert.notEqual(list()[0].rid, first.rid);
    }
    assert.match(await page.innerText("#modal"), /0 CC/);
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
    if (!process.argv.includes("--manual")) {
      await page.reload();
      await click("View result");
      assert.equal(await page.innerText("#modal-title"), "Change verified");
      await page.keyboard.press("Escape");
    }
    await page
      .getByRole("button", { name: "View result", exact: true })
      .waitFor();
    assert.equal(list().filter((item) => item.state === "completed").length, 1);
    assert.ok(list().every((item) => item.charged === 0));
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
