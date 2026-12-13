# Hello · your first project in Qtree Desk

You have a program that prints **Helo**. Fix one missing letter and see
how qtree checks your work. You can do the whole exercise on one computer
with no AI account and no inference charges.

## Choose where to start

- **Practice in a browser.** [Download the interactive guide](https://github.com/CC-David-CC/qtree/raw/refs/heads/main/examples/hello/guide.html).
  Open the saved HTML file in Chromium. It works offline. Its chat and
  buttons are examples. You can try the wrong answer and start over.
- **Use an existing Desk with hello already set up.** Open a terminal and
  enter `qtree desk --project hello`. Leave that terminal open. Skip to step 1.
- **Run real software on a new computer.** Follow the setup below.
  The GitHub source includes the program, the test and the controller.

### Set up a single computer

Use Linux with Git, Python 3.11 or later, Chromium and working bubblewrap
(user namespaces enabled for `bwrap`). No GPU, WebOS, Codex or other
computers are required. Open a terminal from your applications menu.
Enter each line separately, pressing Enter after each one.

~~~sh
git clone https://github.com/CC-David-CC/qtree.git
cd qtree
python3 examples/hello/start.py
~~~

Already cloned the repository? Run just the last line from its root.
If your browser uses another command name, add `--no-open` and open
the private address it prints on the same computer. Keep that address
private because it grants control of the lesson.

The launcher creates a small local Git repository in
`~/Projects/qtree-lessons/practice/hello` and a separate record of your
jobs in the adjacent `.state` folder. The helper runs while the launcher
is open. Press Ctrl+C in that terminal to stop it after the lesson.
Run the same command again to reopen your project and job history.
If Git has no configured identity, the exercise uses a local test identity
in this new repository only.

## 1. Find the program

The left sidebar should say **hello** under **Selected project**.
Choose **Source** and click **hello.py**.
Click the file name to read the program. **Details** shows information
about the file, such as its length and fingerprint.

~~~python
print("Helo")
~~~

Python displays the letters inside the quotes. The program runs, but
one letter is missing. Try reading the word aloud and spelling it.

This is your **project**. It contains the program and a second file,
**check_hello.py**, that checks the printed word. The project **home**
is the computer that keeps these files and the job records. In the
single-computer setup the home is your own machine.

### Find the same file without Desk

On the project home, open a second terminal. For the single-computer
practice launcher, type these commands one at a time.

~~~sh
cd ~/Projects/qtree-lessons/practice/hello
pwd
ls
cat hello.py
python3 hello.py
~~~

For an existing **registered** Hello lesson, use
`cd ~/Projects/qtree-lessons/hello` for the first line. If your home is
another computer, these files live there. The local operator's **Source**
view shows the actual path next to **On this computer**.

`pwd` prints the folder you are in. `ls` lists its files. `cat` reads
the code. Python runs it and prints **Helo**. That's the entire program.
Leave the spelling as it is for your first job.

If a click says **Disconnected** or **Failed to fetch**, start Desk the
same way you opened it the first time. Use the new window and keep the
terminal running. Check **Jobs** before submitting anything again.

## 2. Understand where a thread fits

Imagine this short chat.

> **You** — The program prints Helo. What needs changing?
>
> **Assistant** — Add a second lowercase L.
>
> **You** — What word should it print now?
>
> **Assistant** — Hello.

That is **one thread**, with **two turns**. Each question and its reply
make one turn. The example only gives advice. Nobody has submitted a
job yet. You already know the edit, so the real exercise can skip chat.

A configured installation can use `qcodex` for a local Qwen chat or
`codex` for OpenAI. The app server manages conversations and tools.
Model requests may cost money or credits. You can discuss a project in
several threads and use a single job to test one decision. A thread ID
identifies a conversation. A run ID identifies one Desk job, even if a step is retried.

## 3. Give qtree a job

A **job** is one piece of work. In this exercise the project author has
already supplied the exact change. You decide whether it should run.

### In Desk

![The guided change in Desk shows Helo changing to Hello and a green Fix the spelling button.](starter.png)

1. Check **Selected project**. It should say **hello**. If you see a different project, choose **Open hello** or use the project list. Refresh if you just added it.
2. On **Source** or **Jobs**, choose **Fix the spelling**. The preview should show `hello.py`, `Helo → Hello` and **0 CC**.
3. Stop here to read the preview. **Keep for later** saves it. **Discard preview** cancels it.
4. Choose **Approve and run** to run the test and check the fix in a separate copy.

### In Qcodex

On the project home with Qcodex and the registered lesson installed,
type `qcodex` in the terminal. At the Qcodex prompt enter

~~~text
/project hello
~~~

Choose **Fix the spelling** with the arrow keys and Enter. Read the
change and select **Approve and run** when ready. **Back to chat**
leaves the preview available. Type `/team` to return.

The registered project has one shared job history. If you started in
Desk, Qcodex offers **Review preview**, **Check progress** or **View
result** for the same job. You can start in Qcodex and finish in Desk
too. The standalone practice launcher uses its own private history.

### Optional practice entering the edit yourself

Choose **New job**, then **Fix a bug**.
Use the following values exactly. Leave out the quotes.

| Field | Type this |
|---|---|
| Question or purpose | Fix the spelling |
| Exact original | Helo |
| Replacement | Hello |

Choose **Preview job**. Check that the file is **hello.py**, that one
edit is shown, and that there are no model calls and a limit of 0 CC.
Choose **Approve and run** when the preview matches. This creates a real
repair in a separate working copy.

## 4. Learn what the test proves

A **test** compares what happens against what you expect. This test
expects the word **Hello** and a newline. First, qtree confirms that the
original program fails. Then it tries the edit on a separate copy.

The successful result says **2 of 2 passed**. The same spelling test
is run once for the proposed edit and once for the assembled project.
There is only one rule to understand.

## 5. Read the result

Wait for **completed** and **verified**. Use **Refresh** if needed.
You can always return through **Jobs → Fix the spelling**.

The **result** records what happened, what it cost and what passed.
Git saves the corrected copy as a **commit** on a **branch**, a named
version you can review. Your ID will be different from someone else's.

| Where you click | What you should see |
|---|---|
| **View source → hello.py** in the completed job | `print("Hello")` |
| **Source → hello.py** in the sidebar | `print("Helo")` |

Both versions are supposed to exist. You can inspect the repair before
deciding whether to use it. Nothing is automatically merged, published
or installed. The full lesson used one project, zero required chat
threads, one submitted job, one test and one result.

### For people who already run a qtree project home

The standalone launcher keeps its practice history separate. To add a
fresh **hello** project to an existing qtree service instead, run
`python3 examples/hello/start.py --register` from an up-to-date qtree
checkout on that home. The project lives in
`~/Projects/qtree-lessons/hello`. The command checks for a conflicting
registration or directory before creating anything. It leaves the first
job for the learner. No installation target is registered.
The guided action is opt-in for new projects. Existing registrations
keep their profiles. Older Hello lessons can still use the manual form.

On another enrolled computer, first check `qtree projects` for a naming
conflict. Use `qtree project link hello HOST` with the actual home name.
Open `qtree desk --project hello` on that computer. In a linked Qcodex
chat, `/project hello` selects the project for project commands and
`/team` opens its controls. The chat's working directory stays where it
was. Selecting a project does not copy the home files into a chat.

See the [Desk guide](../../DESK.md) for other project types, permissions
and workspaces. The [regression test](../../test_hello_lesson.py) runs
this repair using temporary files and verifies both versions.
With Chromium and Node's `playwright-core` available, run
`node examples/hello/desk-smoke.cjs` from the repository root. This
browser test uses a temporary home, compares both versions and checks
the warning after the launcher stops. Set `CHROMIUM` to the browser
executable if needed.
Add `--manual` to exercise the longer form. See the
[usability review](USABILITY.md) for the simulated sessions and their limits.
