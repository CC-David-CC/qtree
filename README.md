# qtree

**[Start a new project](BASIC.md)** with `qtree desk` or `/project` in Qcodex.
Give it a name. Open a terminal or chat in the new folder. Run Python tests
on the files you save, even before your first commit.

**[Try the guided Hello lesson](examples/hello/README.md)** to practice reviewing a separate tested branch. No AI account or fleet required.

**Ask another machine a question about work your GPU already did.** Compare
the answer with another branch, pick up where you left off, or give a
different Surface its own task directory.

Imagine your GPU has read a long book. A checkpoint saves the work it did
while reading. A compatible CPU can open that save and answer a short
question without reading the entire book again. Copying the save to a
second machine takes time and credits. If you only have one question,
the original GPU may still finish sooner.

## Open the local fleet controller

Run `qtree desk` for a private Chromium window. Choose **Fleet** to inspect app servers,
RAM, disks, source lines and jobs. Drag a supervised job to a compatible
host to copy or move its tested files, open a fresh dedicated session,
or do both. Desk preserves the confirmed [session permissions](DESK.md#session-permissions)
when you move a job. Run `qtree desk --agent --no-open` for a separate session
that can inspect and prepare work. See [Qtree Desk](DESK.md) for setup,
permissions, placement and cleanup.

## Work on a project from Qcodex

For a first supervised team job, [register Hello](examples/hello/README.md#for-people-who-already-run-a-qtree-project-home)
on the project home. Enter `/project hello` in Qcodex and choose **Fix the spelling**.
Check the exact change and price before approving. Desk and Qcodex can
reopen the same preview and tested result.

Use `/project number-lab`, then `/team`. By default, a local model can
select supplied source lines. A human or trusted lead supplies exact
edits in Desk or via `qtree code --project NAME submit edits.json`.
Select **Review exact edits** to see the scope before approval. The home
runs isolated checks while the Surface sleeps. **Workflow history** opens
the result, tested branch or separate install preview.

[Project workflows and code maps](CODE_WORKFLOWS.md) · [Pilot results](CODE_RESULTS.md) · [Complaint-to-branch trial and eight-level scorecard](REPAIR_RESULTS.md)

On enabled projects, choose **Lab · Plan and build** or use
`/fanout --lab --build --auto`. Describe the change and approve the scope
and cost once. The controller selects assignments, pauses for unresolved
choices and returns tested local branches. See the
[planning guide](CODE_WORKFLOWS.md#let-qtree-plan-a-feature) and
[automatic build trials](PLANNING_RESULTS.md).

For an assigned feature, one approval can cover several files and related
repositories. The home tests the selected commits together and returns one
reviewable result with a local branch in each repository. See the
[setup and controls](CODE_WORKFLOWS.md#build-an-assigned-feature-across-files-or-repositories)
and [Levels 5 and 6 results](BUILD_RESULTS.md).

## Let software manage the work

[Deterministic harness](HARNESS.md) · [Qualification results](HARNESS_RESULTS.md)

Try `/fanout --harness {"category":"verify","inputs":{"a":6,"b":11}}`
in Qcodex. Review the free Python run, approve it and look for **Verified
answer 17**. The controller checks both replies itself. You can use the
same recipe with explicitly selected WebOS workers.

## Run a workflow

[Workflow guide](WORKFLOWS.md) · [Measured results](QUALIFICATION.md)

Try `/fanout --flow digits` in Qcodex. Run independent questions in sequence
on one GPU, or approve multiple workers for the same definition.

## Coordinate a team

[Project teams and approvals](TEAMS.md) covers the Python controller,
native Qcodex commands and optional OpenAI collaboration. After installing,
run `qtree service install`. Use `/fanout --lab QUESTION` in a selected project after a GPU turn
and open `/team` → **Team runs** to read the result.

Use [pull writers and project moves](WRITERS.md) to enable `/fanout --lab --edit`,
verify a combined commit and move a project to another home.

## Try it

On Linux with Python 3.11+, Git and a configured
[Qcodex](https://github.com/CC-David-CC/codex/tree/qcodex/worker-placement/qcodex)
installation, run these commands from this checkout.

```bash
python3 -m unittest -q
./install.sh
qtree
```

Select a turn and press **i** to inspect it. **f** forks from a completed
turn, **c** asks a CPU, **g** asks a GPU, and **m** then **d** compares
two answers. Generating an answer can spend CC. A short CPU question
needs a compatible GPU save. The first one can take minutes while the
CPU processes its instructions.

The [user guide](USAGE.md) covers transfers, preparation, Git worktrees,
remote assignments and recovery. [Fleet design](FLEET.md) explains
ownership, native Qcodex controls and the limits of checkpoint
reuse.

## Connect your own Surfaces

[Example configuration](fleet.example.toml) lists SSH aliases and optional
relay paths. Use your own SSH configuration for addresses and authentication.
To customize the client list, copy the example to
`~/.config/qtree/fleet.toml` or point `QTREE_CONFIG` at your own file.
The example reader list is only for the offline locator exercise.
Use the authenticated service catalog for live inference.

The standalone client began in
[app-server-play](https://github.com/CC-David-CC/app-server-play/tree/6e67796).
That repository contains the app-server lessons and checkpoint experiments.
This repository contains the qtree client and tests. It uses the same local
journal and installation paths as the original client.
