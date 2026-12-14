// Real Desk server and browser, isolated account and stub desktop applications.
// Run with playwright-core on NODE_PATH and CHROMIUM pointing at Chromium.
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const { once } = require("node:events");
const {
  mkdtempSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  writeFileSync,
  rmSync,
  existsSync,
} = require("node:fs");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { chromium } = require("playwright-core");
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  const home = mkdtempSync(join(tmpdir(), "qtree-basic-"));
  const bin = join(home, "bin");
  mkdirSync(bin);
  for (const app of ["xfce4-terminal", "xdg-open", "qcodex", "codex"]) {
    writeFileSync(
      join(bin, app),
      '#!/bin/sh\nprintf "%s\\n" "$PWD" "$@" >> "$HOME/launch"\n',
      { mode: 0o700 },
    );
  }
  const env = {
    HOME: home,
    XDG_STATE_HOME: join(home, "state"),
    PATH: bin + ":" + process.env.PATH,
    QTREE_CONFIG: join(__dirname, "hello/practice.toml"),
    DISPLAY: ":999",
  };
  const program = process.env.QTREE_BIN || join(__dirname, "../qtree");
  const cli = (...args) =>
    execFileSync(program, args, { env, encoding: "utf8" });
  const server = spawn(program, ["desk", "--no-open"], {
    env,
    stdio: ["ignore", "pipe", "inherit"],
  });
  let browser;
  const failures = [];
  const exit = once(server, "exit");
  try {
    const [data] = await Promise.race([
      once(server.stdout, "data"),
      exit.then(() => {
        throw Error("Desk exited");
      }),
    ]);
    const url = data.toString().trim();
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM || "chromium",
    });
    const page = await browser.newPage({
      viewport: { width: 1120, height: 790 },
    });
    page.setDefaultTimeout(6000);
    page.on("pageerror", (e) => failures.push(e.message));
    const idle = () =>
      page.waitForFunction(() => !document.body.hasAttribute("aria-busy"));
    const click = async (name) => {
      await page
        .getByRole("button", { name, exact: typeof name === "string" })
        .click();
      await idle();
    };
    const shows = async (text) =>
      page.getByText(text, { exact: false }).first().waitFor();
    const shot = async (name) => {
      if (process.env.QTREE_SHOTS)
        await page.screenshot({
          path: join(process.env.QTREE_SHOTS, name + ".png"),
        });
    };
    await page.goto(url);
    await shows("No Basic projects yet");
    await shot("start");
    await click(/^Open existing project/);
    await click("New project");
    await page.fill("#basic-name", "../escape");
    await click("Create project");
    await shows("Use 1 to 64");
    assert(!existsSync(join(home, "escape")));
    await page.fill("#basic-name", "forecast");
    const dir = join(home, "Projects", "forecast");
    await shows(dir);
    await shot("create");
    await click("Create project");
    await shows("No files yet");
    assert.deepEqual(readdirSync(dir), [".git"]);
    assert.equal(await page.inputValue("#project"), "forecast");
    await shot("empty");
    await click("Run tests");
    await shows("no tests");
    for (const tool of ["Open Qcodex", "Open Codex", "Terminal", "Open folder"])
      await click(tool);
    await pause(200);
    const launched = readFileSync(join(home, "launch"), "utf8")
      .trim()
      .split("\n");
    assert(
      launched.includes(join(bin, "codex")) &&
        launched.includes(join(bin, "qcodex")),
    );
    assert.equal(launched.filter((v) => v === dir).length, 5);
    const file = join(dir, "weather.py");
    writeFileSync(
      file,
      'def forecast(): return "dry"\n# <script>throw new Error(123)</script>\n',
    );
    writeFileSync(
      join(dir, "check_weather.py"),
      'from weather import forecast\nimport unittest\nclass TestWeather(unittest.TestCase):\n    def test_weather(self): self.assertEqual(forecast(), "rain")\n',
    );
    await click("Refresh");
    await shows("Files changed since");
    await click("weather.py");
    await shows("<script>throw");
    await click("Done");
    await click("Run tests");
    await shows("AssertionError");
    await shot("failed");
    writeFileSync(file, 'def forecast(): return "rain"\n');
    await click("Run tests");
    await shows("1 of 1 passed");
    await shot("passed");
    const saved = JSON.parse(cli("status", "forecast", "--json"));
    assert.deepEqual(
      saved.history.map((v) => v.state),
      ["passed", "failed", "no tests"],
    );
    assert.equal(saved.commit, "");
    await click("Projects");
    await click(/^New project/);
    await page.fill("#basic-name", "forecast");
    await click("Create project");
    await shows("already registered");
    await click("Cancel");
    cli("init", "clouds");
    await click(/^Open existing project/);
    await page.fill("#basic-find", "clouds");
    await page.locator("#basic-choices button").click();
    await shows("No files yet");
    await page.selectOption("#project", "forecast");
    await shows("1 of 1 passed");
    await page.setViewportSize({ width: 390, height: 844 });
    await shot("mobile");
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    writeFileSync(file, 'def forecast(): return "sun"\n');
    await page
      .getByText("Files changed since", { exact: false })
      .waitFor({ timeout: 14000 });
    assert(
      !(await page.getByText("1 of 1 passed", { exact: true }).isVisible()),
    );
    await page.reload();
    await shows("On " + saved.home);
    await click(/^Open existing project/);
    await page.fill("#basic-find", "forecast");
    await page.locator("#basic-choices button").click();
    await shows("Files changed since");
    assert.deepEqual(failures, []);
    console.log(
      "Basic Desk passed. New, open, launcher paths, files, tests, stale results, switching and mobile layout.",
    );
  } finally {
    if (browser) await browser.close();
    server.kill();
    await exit;
    rmSync(home, { recursive: true, force: true });
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
