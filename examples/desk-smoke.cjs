// Live read-only browser check. A separate short-lived agent session owns this page.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { chromium } = require("playwright-core");

async function smoke() {
  const server = spawn(
    process.env.QTREE_BIN || "qtree",
    ["desk", "--agent", "--no-open", "--hours", "1"],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
  let browser;
  try {
    const [chunk] = await Promise.race([
      once(server.stdout, "data"),
      once(server, "exit").then(() => {
        throw Error("Desk did not start");
      }),
      new Promise((_, reject) =>
        setTimeout(
          () => reject(Error("Desk startup timed out")),
          15000,
        ).unref(),
      ),
    ]);
    const url = chunk.toString().trim();
    assert.ok(/^http:\/\/127\.0\.0\.1:\d+\/#[a-zA-Z0-9_-]+$/.test(url));
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM || "chromium",
    });
    const page = await browser.newPage({
      viewport: { width: 1440, height: 900 },
    });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.name));
    await page.goto(url);
    await page.waitForSelector(".stats");
    assert.equal(
      await page.locator("#role").textContent(),
      "Agent · preview only",
    );
    assert.equal(new URL(page.url()).hash, "");
    await page.locator("#poll").click();
    const hosts = page
      .locator('[data-act="host"]:not(:disabled)')
      .filter({ hasText: "Manage" });
    const count = await hosts.count();
    assert.ok(count > 0);
    for (let i = 0; i < count; i++) {
      await hosts.nth(i).click();
      await page.waitForSelector("dialog[open]");
      assert.equal(await page.locator('[data-act="service"]').count(), 0);
      await page.locator("#close").click();
    }
    await page.locator("#help").click();
    await page.waitForSelector(".projectlist");
    await page.setViewportSize({ width: 390, height: 820 });
    assert.ok(
      await page.evaluate(() => document.body.scrollWidth <= innerWidth),
    );
    assert.deepEqual(errors, []);
    console.log(
      "Desk agent browser check passed on " + count + " responding hosts",
    );
  } finally {
    server.kill("SIGINT");
    if (browser) await browser.close();
  }
}
smoke().catch((e) => {
  console.error("Desk smoke check failed", e.name);
  process.exitCode = 1;
});
