# Hello usability review

The goal was to help someone who has just seen a failing Python test
find a safe next step in Desk or Qcodex.

## What went wrong

A learner had two Desk windows open. The front window showed the jobs
for a different project. The Hello window showed two files, but the
learner had to discover **New job**, switch away from Research and
supply the exact edit. In Qcodex the old **Fix bug** path opened a
list of proposals. A first-time user had no proposals.

## What changed

A new project can offer one exact change supplied by its owner.
Hello offers **Fix the spelling**. Opening it saves a preview.
Only **Approve and run** starts the work. The original file stays in
place. The example exercises the controller without asking a model
to diagnose or write code.

## Walkthrough and feedback

These are engineering observations from scripted interactions and a
visual review of Chromium and terminal screens. They are organized
using [Jakob Nielsen’s ten usability heuristics](https://www.nngroup.com/articles/ten-usability-heuristics/).
No completion rate or satisfaction score was measured with people.

| What we checked | Observation and response |
|---|---|
| Can I tell where I am? | The project and home appear above the work. The action changes from the preview to progress to the saved result. |
| Does it use familiar language? | The first button names the change. The preview shows the old and new spellings. |
| Can I back out? | Keeping a preview lets me return. Discarding it leaves a cancelled record. A fresh attempt requires another approval. |
| Are the two interfaces consistent? | Desk and Qcodex show the same edit, job ID and approval. Each client can reopen work started by the other. |
| What prevents mistakes? | A stale button from another project or revision is rejected. Repeated clicks refer to the same preview. Protected tests cannot be starter targets. |
| Do I have to remember commands? | The Fleet screen offers **Open hello** when Hello is the only guided project. **Fix the spelling** supplies the registered edit. |
| Can experienced users still work quickly? | The exact-edit form and Qcodex's **All team tools** remain available. |
| Is the first screen focused? | Approval shows the edit, zero cost and effect on the original. Detailed execution records stay folded in Desk. |
| How can I recover? | A stopped launcher causes a persistent disconnection message on the next request. It directs me to reopen Desk and check Jobs before retrying. |
| Where can I get help? | The [lesson](README.md) explains the file location, test, project selection, chat and separate branch. |

## Reproduce the checks

From the repository root, on Linux with Python, Git, bubblewrap, Node,
Chromium and Playwright Core installed, run

~~~sh
python3 -m unittest -q test_starter test_hello_lesson test_desk
node examples/hello/desk-smoke.cjs
node examples/hello/desk-smoke.cjs --manual
~~~

If needed, set the CHROMIUM environment variable to the browser
executable. Each browser run uses a fresh temporary home. The tests
cover project switching, a newly registered project, cancellation,
duplicate input, a narrow screen, approval, both file versions,
reopening the result and a stopped launcher. The Python tests also
exercise the Qcodex menu handler in both directions and check that
unrelated server instances get no stop command.

In separate live checks, an installed Qcodex client ran in a disposable
terminal against a restored copy of the lesson. A terminal approval
produced a result readable in Desk. A Desk approval produced a result
readable in Qcodex. Both returned a tested branch for 0 CC. The one
spelling test ran at the file and project levels. No second independent
test was implied by the two passing checks.

The Fleet browser check used seven responding hosts. It observed their
activity. Ownership refusal tests used simulated service records.
No unrelated app server needed to stop.

The full regression suite for this release passed all 247 tests on
the build host. On the Surface, 241 passed and six environment-specific
tests were skipped. The guided and manual browser runs both passed.
The offline lesson also passed scripted navigation checks at 390, 1140
and 1540 pixels wide.

## Next check with a learner

Give a new learner the failing test and open Desk on the wrong project.
Without naming a button, ask them to find Hello, explain what approval
will do, stop before approving, then reopen the preview in Qcodex.
After approval, ask them to show both file versions. Record the first
point where they need help. A scripted pass cannot establish whether
a person will notice the right control.
