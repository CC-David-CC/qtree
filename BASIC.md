# Your first everyday Qtree project

A **project** is a folder you can reopen by name. A **thread** is one
conversation. Several threads can work in the same folder. If a chat saves
a file there, you can see that file in a terminal and in Desk.

A **test** is a piece of code that checks an expectation. A **result** is
what happened when Qtree ran the tests against particular saved files.
You can do all of this without creating a team job.

## Open Desk

On Linux use Python 3.11+, Git, Chromium and bubblewrap with user namespaces
enabled. From a checkout of this repository, run `./install.sh` once. Put
`~/.local/bin` on your PATH. The shell and Desk work without an AI account.

```bash
qtree desk
```

Keep that terminal open. The browser opens **Projects**. Choose **New project**,
enter `weather-app` and check the folder shown before clicking **Create project**.

You now have `~/Projects/weather-app` on the computer named in the heading.
Git is ready on `main` with no commits. There are no starter files or forms
to fill out. The optional subfolder `lessons` would place a new project in
`~/Projects/lessons/weather-app` instead. Choose a different name if that
folder already exists.

## See a file appear

Choose **Terminal** in the project. Check your location and open an editor.

```bash
pwd
nano weather.py
```

Type this line and save. In nano, press Ctrl+O, Enter, then Ctrl+X.

```python
print("dry")
```

Run `python3 weather.py`. You should see `dry`. Return to Desk and click
**Refresh** or wait for the next update. Click **weather.py** to read what
you saved. Unsaved text in your editor stays in the editor.

## Give the project one rule

In the same terminal, run `nano check_weather.py`. Enter the following
test and save it. Suppose our expected forecast is rain.

```python
import subprocess
import sys
import unittest


class Forecast(unittest.TestCase):
    def test_output(self):
        actual = subprocess.check_output([sys.executable, "weather.py"], text=True)
        self.assertEqual(actual, "rain\n")
```

Choose **Run tests** in Desk. You should see **failed**. That means the
program printed `dry` and the test expected `rain`.

## Try one chat

Choose **Open Qcodex** for your WebOS model or **Open Codex** for OpenAI.
You need the corresponding client and account. Review the directory in any
trust prompt. The conversation starts in your project. Send this request.

> Read check_weather.py. Fix only weather.py to meet the test. Leave the
> test unchanged and don’t commit anything.

You can also edit `weather.py` yourself and save `print("rain")`.

Run `python3 weather.py` in your original terminal. It should print `rain`.
Choose **Run tests** in Desk again. Look for **1 of 1 passed**. Click
**Earlier runs** to see the failure. A passing result means that the tests
you ran passed. Review the test itself if a model wrote or changed it.

The chat edits real files according to its permissions. Qtree tests a
temporary copy and keeps the originals where you saved them. You can make
your first Git commit yourself when you're ready.

```bash
git status
git add weather.py check_weather.py
git commit -m "Print the expected forecast and test it"
```

## Come back later

Choose **Projects** then **Open existing project** and pick `weather-app`.
That opens the files and the recent test history. To continue a particular
conversation, resume it in the client you used. Opening a fresh chat starts
another thread.

**Open existing project** lists Basic projects created by this account here.
Older team projects and guided lessons remain in the sidebar selector.
This flow does not import or convert existing repositories.

## Other ways to reach the same folder

In [Qcodex 0.177.0](https://github.com/CC-David-CC/codex/tree/qcodex/worker-placement/qcodex)
or later, start a local chat and enter `/project`. Choose **New project** or
**Open existing project**. Use `/team` inside the project for files, tests,
the latest result or Desk. Finish active work and save drafts before switching.
Declining folder trust leaves the chat where it was. You can reopen a folder
you already created. Use `/projects` for the longer list of project homes.

From the shell, pick the command you need. Create a project only once.

| Purpose | Command |
|---|---|
| Create a new folder from anywhere | `qtree init weather-app` |
| Create under a subfolder | `qtree init weather-app --parent lessons` |
| Register an empty directory you just made | `qtree init` from inside it |
| Reopen in Desk | `qtree open weather-app` |
| Start a fresh local chat | `qtree open weather-app --qcodex` |
| Start a fresh OpenAI chat | `qtree open weather-app --codex` |
| Check saved files | `qtree check weather-app` |
| See the path and latest result | `qtree status weather-app` |

You can omit the name for checks and status from the root of the folder.
Add `--json` to `init`, `check` or `status` for a script. A check returns
exit code zero only for a pass matching the current files.

## Where the work happens

Basic uses the local Linux account. Desk talks to Qtree on loopback.
Qcodex and the shell call the same local project code. Qtree remembers
the folder and ten recent results in its private state directory. The
default is `~/.local/state/qtree`. Back up project files separately.
A model may run on another machine. The folder and checks stay here.
Creating a project and running checks make no model requests. Sending
a chat prompt may share project content with the configured provider and
incur charges. WebOS credentials alone grant no project access.

A team project has one designated project home that coordinates durable
jobs. Different projects can have different homes. An always-on home can
continue approved team work when a laptop sleeps. This local Basic flow
has no background job, automatic replication or remote project migration.

## What gets checked

- Save Python standard-library `unittest.TestCase` tests in files named
  `test*.py`, `check_*.py` or `*_test.py`. Other languages can appear in
  the file list. Only the Python test runner is enabled here.
- Checks run in a disposable, networkless copy with a 60-second timeout.
  The snapshot includes new and changed saved text files. Hidden files,
  ignored untracked files, build products and dependency folders are left out.
  Limits are 1,500 paths, 1 MiB per text file and 32 MiB of text in total.
- Unsupported paths, links, binary files or possible credentials can prevent
  a complete check. Review **excluded** in the file list. Missing tests,
  skipped tests, runner errors and incomplete checks cannot produce a pass.
- If the saved files change, the old result is marked out of date. Run tests
  again. A missing or replaced project folder must be restored before use.

## Reproduce the checks

Run `python3 -m unittest -q test_basic`. With Chromium and Playwright Core
on Node’s module path, run `node examples/basic-smoke.cjs`. Set `CHROMIUM`
to the browser executable as needed. The tests use disposable homes and
the browser test substitutes launchers to verify their arguments.

The local pilot also used a real Qcodex chat with Qwen. It created two files,
reproduced a failing forecast test, changed the program and passed the same
test. The test file's checksum stayed identical. Switching to a second project
started a new conversation in an empty folder. The embedded app-server tests
check that opening a different project calls `thread/start` and preserves the
old thread. The ordinary directory switch retains its own behavior.
