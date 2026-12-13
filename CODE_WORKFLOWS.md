# Project workflows and code maps

The Surface is the control panel. The project home remembers the job,
schedules the workers and tests the changes. Each writer has a specific
question or one proposed edit. The home decides what passes. Closing
Qcodex after approval leaves the coordinator running.

## Start with supervised jobs

Open `qtree desk` in Chromium or select a project in Qcodex and open
`/team`. [Supervised jobs and Desk](DESK.md) explains source selection,
exact lead edits, verified branches, placement and the separate activation
step. The earlier experiments below require an explicit `--lab` for
model-written answers, proposed patches or automatic planning.

## Try the four lab jobs

In Qcodex, select a registered project with `/project number-lab` and open
`/team`. A preview shows the revision, files, worker groups, CC ceilings,
rates and checks. Review the registered requirements even if the brief
looks familiar. A profile names the work this project can accept.

| Job | Example | What to look for |
|---|---|---|
| Fix bug | `/fanout --lab --fix Correct the three Number Lab failures` | Reproduced failures, isolated proposals, a tested branch and unchanged original checkout |
| Build feature | `/fanout --lab --build Add a configurable starting number` | A pause to confirm examples, then implementation, documentation and checks |
| Research | `/fanout --lab --research Explain duplicate detection` | Independent findings, exact source lines, interpretations and gaps |
| Review changes | `/fanout --lab --review Check compatibility and tests` | Pinned diff, affected callers, ranked observations, actual test outcomes and unresolved risks |

Number Lab starts broken. **Fix it first.** Open **Workflow history**,
select the successful fix and choose **Build feature from branch (lab)**. That
fills in the right `--from` argument. A build requires a passing baseline.
The original guide is protected by an exact-text test, so the feature adds
`USAGE.md`. Review the resulting branch from its result menu. Use
`/result wf-…` in the same project to revisit a job. A fresh review without
a run uses the configured comparison commit or the first parent of HEAD.
Select a branch for a repository with just one commit.

Use `/fanout --lab --research --serial QUESTION` for one writer at a time. To pin
one particular worker, use the CLI below. The optional argument order is
`--from RUN`, `--serial`, then `--external`. External research uses only
operator-registered text snapshots under `external/`. No worker can supply
a URL, executable, new repository or arbitrary revision.

### Explore a revision

**Explore code** opens the current committed files. **Explore this revision**
on a tested result opens the delivered commit. Select a symbol or file
to read its source. **Open interactive viewer** starts a local server on
the initiating Surface. If a browser does not open automatically, use the
displayed private link on that machine. The link expires in 15 minutes.
Keep it private. The viewer uses a random access token, loopback binding,
same-origin requests, no persistent browser storage and the existing
authenticated home connection. It exposes read operations only.

Search, expand folders, follow connected symbols, filter by relationship
or provenance, change zoom, and compare the diff and history. Clicking a
line number copies a citation. **Test coverage** highlights executed lines
for this revision. A blank line in that overlay makes no statement about
whether a test is missing.

| Label | Meaning |
|---|---|
| Confirmed | A language service resolved the reference to a location in the approved files |
| Inferred | Syntax found a unique plausible name or module match |
| Unresolved | The evidence was ambiguous, incomplete or outside the scope |
| Observed | A successful instrumented check reported execution |

### App and CLI examples

Run the following on a linked client. Save the run ID and approval proof
from the preview. Each preview is inert until explicitly approved.

```sh
qtree code --project number-lab map
qtree code --project number-lab map callers --params '{"term":"make"}'
qtree code --project number-lab fix --lab 'Repair the failing requirements'
qtree code --project number-lab approve RUN PROOF
qtree code --project number-lab status RUN
qtree code --project number-lab view --run RUN
qtree code --project number-lab build --lab 'Add a configurable start' --base-run FIX_RUN
qtree code --project number-lab approve BUILD_RUN PROOF
qtree code --project number-lab status BUILD_RUN
qtree code --project number-lab confirm BUILD_RUN CONFIRMATION examplesApproval yes
qtree code --project number-lab review --lab 'Check the changed behavior' --base-run BUILD_RUN
qtree code --project number-lab research --lab 'Explain duplicate detection' --base-run FIX_RUN --serial --workers qwen4-llm-60-gpu --max-cc 20000
qtree code --project number-lab audit RUN --live
qtree code --project number-lab replay RUN
```

`CONFIRMATION` is the fresh digest from the paused status. Use
`openaiApproval` for a separately offered request. Use `no` to decline.
`list`, `inspect`, `pause`, `resume` and `cancel` use the existing workflow
journal. A receipt with unknown settlement requires reconciliation.
Resume never silently redispatches an uncertain paid call. Offline replay
checks the graph, recorded approvals, artifacts, receipts, spending and
integration evidence. It reads the recorded answer without re-running
tests or inference. Inspect the retained commit for current test results.

The async Python API uses the same private service.

```python
from qtree_code import service

async def prepare_review(project, run):
    links = await service.query(project, "callers", rid=run, term="make")
    preview = await service.preview(project, "review", "Check callers", base_run=run)
    return links, preview
```

After a human approves the displayed scope, use `await service.approve(preview)`.
Poll with `await service.request(project, "status", rid=run)`. Send a current
human choice with `await service.confirm(paused_row, True)`.

## Install and register on the home

Use [team setup](TEAMS.md) for SSH enrollment, the project coordinator and
client links. Run `./install.sh` on each client and home. Restart
`systemctl --user restart qtree` on a quiescent home. The optional home
toolchain installer is `bash qtree_code/install-tools.sh` in this checkout.
It targets Ubuntu 26.04 x86-64, Python 3.14, rustup, Git, GCC, APT, venv,
bubblewrap and prlimit. The versioned directory is
`~/.local/share/qtree-tools/v1`. The installer uses pinned package versions
and needs a repository or mirror that still carries them. Regular analyses
and test commands run offline. The Surfaces use the home tools remotely.

To reproduce the synthetic fixture from the repository root, choose a
fresh destination. The example requires a configured Git author.

```sh
lab="$HOME/Projects/number-lab-demo"
mkdir "$lab" && git -C "$lab" init -b main
python3 - "$lab" <<'PY'
from pathlib import Path
import sys
from test_code import FILES
for name, body in FILES.items():
    with (Path(sys.argv[1]) / name).open("x") as f:
        f.write(body)
PY
git -C "$lab" add maker.py checker.py guide.txt test_numbers.py
git -C "$lab" commit -m 'Start the Number Lab exercise'
qtree project add number-lab-demo --repo "$lab" --path maker.py
qtree code --project number-lab-demo register examples/code/number-lab.json
```

On the Surface run `qtree project link number-lab-demo naked-builder`.
The legacy project registration and the code profile are separate.
Registration is an operator action on the home. Profiles are trusted
configuration. Review every path, command and fixture. A different profile
requires a new approval. The code map is private and stays outside Git.

### Write a project profile

Start with [the example](examples/code/number-lab.json). A read-only profile
can be as small as `{"read":["README.md","src/example.py"],"checks":[]}`.

* `read` lists regular committed files, including docs and tests. `test_files`
  adds private dependencies to the test snapshot. These additional files
  stay out of model prompts and the viewer. Explicitly list new files in
  `read` and mark their build part `create`. `history` enables up to 40
  scoped commit subjects, on by default. `external` maps approved source
  names to text. Exclude secrets at registration, even with text screening.
* `checks` contains fixed integration argument vectors. Each `fix` or
  `build` part has a unique path and a goal. A repair needs an assertion
  failure, a registered failure marker and exit 1, a trusted fixture, or
  registered examples. A missing dependency or an unrelated test crash
  cannot establish a reproducer. A passing independent part is left alone.
  Select a single target with `--part PATH` when the full suite can pass.
* `target` is a Python module and function. Each example supplies JSON
  `args`, optional `kwargs` and `expected`. For a feature lacking examples,
  a writer drafts data and the user confirms it before editing. For a bug,
  the operator must provide the expected result independently. qtree
  renders frozen unittest cases. Other languages use registered commands
  and independent fixtures. Documentation parts use `documents` with
  explicit `required` phrases. Keep them separate from code parts.
* A writer returns one exact, unique replacement in one approved file.
  The controller checks the candidate in a detached worktree, integrates
  accepted changes, repeats per-part and full checks and verifies the
  staged bytes, tree and parent. The branch is `task/RUN/tested`. Delivery
  uses compare-and-create. No project push, merge or box-git exchange
  happens automatically. The older remote-writer path remains available.
* `workers` restricts operator-approved groups. Discovery still applies
  fleet exclusions. Defaults are available approved GPUs, four concurrent
  tasks, 18,000 CC per request and 100,000 CC per run. Configure
  `per_request` and `max_cc` on the home. A client can lower the total.
  A cap can stop a run before all retries. The two local attempts per part
  can each use at most two additional batches, each containing up to three
  typed reads of up to 20 items, with 3,500 characters total per batch.
* `openai` permits an offer after rejected local edits. The approval shows
  the exact project prompt. Only failed parts are shared. A separate
  ephemeral Codex invocation runs in an empty folder with read-only
  settings, shell, apps, multi-agent and web search disabled. Its proposal
  goes through the same gates. OpenAI account usage is separate from CC.
  The pilot used Codex 0.177.3, GPT-6.3 Astra and max effort. Check the
  executable visible to the service and the actual model with a live
  smoke test. Store sign-in material outside the repository. A copied
  ChatGPT session can later require a fresh sign-in.
* An optional MCP process exposes `qtree_map` only when launched with
  `QTREE_MAP_PROJECT` and `QTREE_MAP_RUN`. Its `queries` argument is a JSON
  string containing a list. Two additional MCP batches per approved run
  are journaled. MCP cannot approve, write code or execute commands.

### Language services and coverage

| Language | Static and semantic tools | Example coverage argument vector |
|---|---|---|
| Python | AST, symbol table, Pyright | `["python","-m","unittest","-q"]` |
| Rust | Tree-sitter, rust-analyzer, LLVM | `["rust","--test","lib.rs"]` |
| C | Tree-sitter, Clang, LLVM | `["c","test.c"]` |
| C++ | Tree-sitter, Clang, LLVM | `["cpp","test.cpp"]` |
| JavaScript | Tree-sitter, TypeScript compiler, V8 | `["v8","test.js"]` |
| TypeScript | Tree-sitter, TypeScript compiler, V8 | `["v8","test.ts"]` |

Put these vectors in `coverage`. Coverage is collected separately after
successful integration. The adapters support standalone instrumented
programs, Python modules and Node-compatible TypeScript. They do not
infer arbitrary build systems or fetch dependencies. Static links can
remain unresolved with macros, generated code, external imports, complex
build flags or dynamic dispatch. The map limits inputs to 1,500 files,
1 MiB each, 32 MiB together. Language server lookups are bounded to 512
positions per Python or Rust analysis. A private SQLite FTS index stores
line text. Syntax is cached by file path and content hash. Revisions
rebuild relationships, so renamed or removed files leave the active map.

### Optional CPU reuse

Preparation is separate from the job. On the home, preview a GPU
checkpoint over the approved source of a verified branch.

```sh
qtree code --project number-lab parent qwen4-llm-60-gpu --base-run FIX_RUN \
  --source maker.py --source checker.py --source test_numbers.py --source guide.txt
```

Review the actual prompt and rate, then repeat that same command with
`--approve RUN PROOF` using the parent preview. Omitting both the source
list and base run prepares generic instructions only. Select the matching
CPU explicitly in a subsequent preview, for example
`qtree code --project number-lab research --lab 'Explain duplicates' --base-run FIX_RUN --workers qwen4-llm-60-cpu`.
A source checkpoint is bound to project, revision, profile and file scope.
Readers receive a short suffix, at most 780 bytes, and up to 128 output
tokens. The software checks the parent quote again before use. Missing
or changed parents require review. This path uses same-host GPU/CPU
pairs. Existing transfer and warming commands keep their own approvals.

## Moving or rolling back

Use the [project move procedure](WRITERS.md). The bundle now carries the
profile, object format, branches and workflow history. Install the tools
and credentials at the new home. Maps can be regenerated. Prepare fresh
CPU parents there. Keep the old home frozen until the move is resolved.

For rollback, settle outstanding work, pause new approvals, restore
the previous versioned qtree symlink on each host and restart its
coordinator. Retain the journal and project repositories. Resume code
jobs only with a compatible controller. The four project workflows
are opt-in applications. The qualified arithmetic recipe and production
promotion policy remain unchanged.

## Try a complaint in health-lab

Select the enrolled practice project in Qcodex and submit the complaint.

```text
/project health-lab
/fanout --lab --fix When I run the fleet health check, subsequent terminal input sometimes disappears. Investigate and fix it without changing existing behavior.
```

Review the source list, write scope, checks, eligible workers and CC limit.
Approve once. Open `/team` → **Workflow history** on any linked Surface.
Choose the run, then **Explore this revision** → **Git changes** to see
the repair and its regression test. Use `/result RUN_ID` to reopen a known
run directly. A fresh approval can spend CC. Viewing a result is read-only.

The original project stays on the broken revision for repeatable exercises.
A verified run leaves a local branch on the project home. The initial
hypothesis can be wrong even when a later edit passes. Look for rejected
attempts, the final checks and the actual diff. [See the measured runs](REPAIR_RESULTS.md).

### Configure automatic target selection

On a project home, use a `diagnose` section in place of fixed `fix` parts.
For example, this profile tests an existing Python regression before any
paid inference and permits a change in one function in either source.

```json
{
  "read": ["reader.py", "parser.py", "test_reader.py"],
  "diagnose": {
    "paths": ["reader.py", "parser.py"],
    "checks": [["python3", "-m", "unittest", "-q", "test_reader.Read.test_empty"]]
  },
  "checks": [["python3", "-m", "unittest", "-q"]]
}
```

Use the same registration, preview, approval and audit commands as other
project workflows. A registered `fixture` can supply a trusted regression
test. An optional `marker` identifies the expected failure. The operator
chooses these checks. The worker cannot choose executable commands.
For this prototype each profile has one registered reproduction, so submit
a complaint about that behavior. A passing or broken test stops before
dispatch. Search uses terms in the complaint. If no eligible function
matches, include relevant project terminology in the next request.

The home checks the selected function and cited line against the pinned
map. Workers can propose a plan and edit within one Python function.
On a failed test the second writer starts from the original code with
the observed result. No rejected plan is repeated as an instruction.
The optional OpenAI request still requires separate review. Tests and
the integration suite must pass before a branch is created.

To create the practice project on another home, run these commands from
a qtree checkout containing the pinned Git object. Use a fresh directory
and an unused project name. The lab's synthetic peers expect qtree's
disposable sandbox. The registration file remains outside the checkout.

```sh
umask 077
lab="$HOME/Projects/health-lab"
profile="$HOME/.local/share/qtree-tools/health-lab.json"
mkdir -p "$(dirname "$profile")"
python3 examples/code/health-lab.py "$PWD" "$lab" > "$profile"
qtree project add health-lab --repo "$lab" --path README.md
qtree code --project health-lab register "$profile"
```

Check the profile's worker names against the enrolled fleet before
registration. On each client run `qtree project link health-lab HOME_HOST`.
The general project link uses the README. The separate code profile
defines the approved read and edit paths.

## Let qtree plan a feature

On a project with an automatic profile, select **Lab · Plan and build** under
`/team` or use `/fanout --lab --build --auto`. Give the behavior you want.
The project owner has already registered the scope and independent
checks. The planner chooses files, groups the outcomes into assignments
and proposes ordering. qtree validates those choices and runs the tests.

```text
/project number-auto-lab
/fanout --lab --build --auto Add an option to generate numbers in reverse order in the library, CLI and guide. Preserve existing behavior.
```

```text
/project qtree-auto-lab
/fanout --lab --build --auto Show the complete number of passing tests in Qcodex results, including individual assignment checks. Exclude all negative numbers and booleans in every category, including old suites. Adding a passed check with a count of -3 must leave every displayed count unchanged.
```

Review the preview. It pins the request, member projects, commits,
readable files, writable files, creation directories, regression and
acceptance commands, integration fixtures, approved GPU groups, rates
and shared CC limit. Generating the preview spends no inference credits.
Approve once to investigate, plan, build, test and create review branches
under the same run ID. You can disconnect while the home works.

- If two eligible plans disagree on targets, coverage, effective order or
  expected results, `/result RUN_ID` shows both. Pick **Use plan A**,
  **Use plan B** or **Cancel**. Neither plan writes before the choice.
- For an example target with no registered expected result, review
  the proposed input and output data. Approve to freeze the examples
  or decline to stop. A plan choice and an example confirmation can
  be separate decisions. Both are bound to the displayed content.
- A verified result includes cited lines, selected files, assignments,
  ordering, test reports and one local `task/RUN_ID/tested` branch per
  member. Use **Explore** and **Git changes** to inspect them. The
  project home leaves each main checkout unchanged. Merging, publishing
  and installing are separate operations.
- An unresolved result can still contain useful evidence. Read the
  rejection and check the criteria before trying another preview. A new
  run has a new budget. A replay uses only journal data.

For one worker at a time, put `--serial` immediately after `--auto`.
To keep every call on one group, also name just that group in the CLI.

```bash
qtree code --project number-auto-lab build --lab --auto \
  'Add an option to generate numbers in reverse order in the library, CLI and guide. Preserve existing behavior.' \
  --serial --workers qwen4-llm-60-gpu --max-cc 150000
qtree code --project number-auto-lab approve RUN_ID PROOF
qtree code --project number-auto-lab status RUN_ID
qtree code --project number-auto-lab replay RUN_ID
```

When paused, use the current status field `confirmation` for the
specific signal. For example, these commands select B or confirm
examples if the corresponding question is pending.

```bash
qtree code --project PROJECT confirm RUN_ID CONFIRMATION planChoice B
qtree code --project PROJECT confirm RUN_ID CONFIRMATION examplesApproval yes
```

Applications can call `await qtree_code.service.preview(project, "build",
brief, auto=True)`, `await service.approve(row)` and `await
service.request(project, "status", rid=row["rid"])`. Pass the current
paused row to `await service.confirm(row, value)`. For `planChoice`,
`True` selects A and `False` selects B. To decline both, send `cancel`.
For `examplesApproval`, `False` declines the examples.

### Register a behavior contract

Use [Number Lab](benchmarks/phase15/numbers.py) for a single repository
or [the paired pilot](benchmarks/phase15/projects.py) for member
permissions. Register profiles locally on the project home with
`qtree code --project PROJECT register PROFILE.json`.

1. Give each member a `read` list, separate `test_files` dependencies,
   nonempty regression `checks`, workers and spending limits. Put the
   owner in each member's `auto_for` map, including the owner's own
   profile. Each `write` list grants existing source and documentation
   files from `read`. A `create` list optionally names directories for
   new immediate children. At least one existing source is needed as
   evidence per member. Test, credential and deployment paths have
   additional restrictions. Use narrow grants.
2. Give the owner one `automatic` contract. Its `members` map binds
   aliases to projects. All `terms` must occur in the request, ignoring
   case. This is a routing check. Read the displayed outcomes before
   approving. Each `outcomes` entry needs an ID, member alias, description
   and fixed checks or a Python `target` with optional data `examples`.
   Provide joint `checks` and optional `fixtures` under `acceptance/`.
3. Reserve exact new test names in the member's `read` list and, for
   non-owner members, grant those names via `build_for`. The controller
   supplies `tests` or generates `test_qtree_examples_I.py` for the
   zero-based outcome index I. Test sources stay outside the planner
   and writer prompts. Choose checks that cover regressions and joint
   behavior. The controller cannot verify requirements beyond those
   checks.

### What the controller decides

The controller runs the baseline first and builds a reproducible catalog
from approved source at pinned revisions. It ranks lines using request
and outcome words, records symbols and shows inferred relationships.
The catalog holds at most twelve files per member and twenty-four overall.
A citation locates the source the controller selected for that ID.
Review the actual diff to assess the implementation.

With a single eligible source, no creation grant and known tests, the
controller can compile the assignment directly. For a wider single
repository it asks a planner and consults a second if the first proposal
is invalid. A paired build uses two independent proposals. Each planner
gets at most two follow-up batches of three bounded excerpts. One valid
proposal can proceed even when the other is invalid. The result lists
the decisions and rejections.

Every outcome must be covered exactly once within its repository.
qtree checks file IDs and grants, adds inferred import and call ordering
and schedules documentation after selected code in its repository.
Missing prerequisites, cycles and misplaced outcomes invalidate a plan.
Equivalent dependency closures agree. A planner suggestion remains
visible in the report. Version 2 gives writers the registered behavior,
source and accepted prerequisite changes directly.

The controller seals one plan and dispatches eligible assignments in
waves. It allows up to sixteen outcomes, sixteen assignments and two
writer attempts per assignment, subject to the approved total. The
workflow has a maximum of six planning calls and 32 writing calls.
Known failures can use a second writer. An uncertain charge requires
reconciliation. The controller uses the same isolated checkout,
sandbox, integration, local branch delivery and recovery checks as
assigned builds. These trials used WebOS GPU workers. They did not
authorize CPU preparation, external sources or an OpenAI fallback.

Keep `--auto` opt-in. Removing the project's automatic grant disables
new automatic previews. Finish or cancel active runs before changing
profiles. Preserve the registered files, revisions, profile and journal
to recheck commits. Version 1 journals remain replayable. New previews
use version 2. For release rollback use the previous installed qtree
release on each participating host after work drains and restart the
user service. Keep a version 2 copy available for replay.

[Results, limits and reproduction](PLANNING_RESULTS.md)

## Build an assigned feature across files or repositories

Select a project with a registered `assembly` profile. One approved
`/fanout --lab --build` starts the complete graph. The project home can keep
working after the Surface disconnects. The two lab projects are opt-in.

```text
/project number-build-lab
/fanout --lab --build Add configurable increments to the Number Lab generator and expose them through a documented command line.
```

Read the preview before approving. It lists the pinned revisions,
workers, rates, spending limit, assignments, prerequisites, registered
test files, checks and integration fixture fingerprints. A project has
one registered build plan. The text you supply adds requirements inside
that plan. Changing the files or dependencies requires the project
operator to update the profile and obtain a new approval.

Use `/team` → **Workflow history** or `/result wf-…` in the selected
project. A verified result lists one local branch and commit per member.
Choose **Explore engine** or **Explore client**, then **Git changes**.
The map for a failed run stays on the approved base. A scripted control is
labelled in history and in the result. Source, raw replies, diffs and run
IDs stay in private storage.

For a single writer at a time use `/fanout --lab --build --serial DESCRIPTION`.
This limits concurrency. A serial run can still use several eligible GPUs
in turn. To pin a single group, use the CLI on a linked machine.

```bash
qtree code --project number-build-lab build --lab \
  'Add signed increments, a CLI and usage examples' \
  --serial --workers qwen4-llm-60-gpu
qtree code --project number-build-lab approve RUN_ID PROOF
qtree code --project number-build-lab status RUN_ID
qtree code --project number-build-lab replay RUN_ID
```

### Configure the graph on the project home

See the [one-repository profile](benchmarks/phase14/numbers.py) and
[paired profiles](benchmarks/phase14/projects.py). The [measured
trials](BUILD_RESULTS.md) distinguish local controls from live Qwen work.

1. Register distinct, clean Git repositories on one project home.
   Each member has its own `read` files, test-only dependencies, fixed
   regression commands and optional worker and credit limits. A non-owner
   must grant the owner the exact writable paths under `build_for`,
   including any newly added tests. Keep `test_files` outside `read`.
2. Give the owner an `assembly` with a name, repository aliases mapped to
   project names under `members`, 1–16 `parts` and joint `checks`.
   Include the owner. Each part specifies `id`, `repo`, `path`, `goal`
   and independent checks. Optional `needs` entries refer to part IDs.
   Assign each file once. Mark new files with `create`. Optional
   `window` selects a one-based source excerpt. It limits prompt context.
   The write grant applies to the assigned file.
3. Supply any new frozen `tests` by member alias and path. Supply
   integration-only `fixtures` by path. The home stages tests alongside
   the changes and runs the joint commands in a fresh sandbox containing
   one folder per alias and an `acceptance/` fixture directory. Only
   registered files enter the sandbox. Tests run with no network or
   access to the live checkouts, private keys or the Git database.
4. Review the common worker pool and the smallest applicable per-call
   and total limits. Only approved GPU groups participate in this build
   mode. CPU preparation, external research, OpenAI fallback, arbitrary
   part selection and `--from` are unavailable in the coordinated plan.
   Ordinary single-project workflows remain available on their profiles.

### What a verified result means

The home tests every original snapshot before calling a writer. Each
writer receives one file assignment and bounded prerequisite diffs.
Accepted changes in the same repository accompany dependent checks.
Independent assignments may run concurrently. A rejection permits one
new proposal against the original source. Only an allowed exception
category, a position in the assigned candidate and, where applicable,
an undefined name found in that source can be extracted from stderr.
The worker cannot select shell commands, alter acceptance tests or grant
itself another file.

The home assembles a commit per repository, reads the committed blobs
back from Git and reruns the existing, assignment and joint checks.
The evidence digest covers the plan, bases, tests, trees, commits and
reports. The result is local. Publication and integration into main
remain separate decisions.

Git has no atomic transaction across independent repositories. During
a crash a subset of refs may exist. Delivery compares existing refs with
the tested IDs and resumes missing refs without calling the writers
again. A conflicting ref stops the operation. Treat the run as delivered
only after the verified result appears. If the project home stops,
inspect the job and use `qtree code --project PROJECT resume RUN_ID`
for an interrupted, paused job after resolving the cause.

Replay checks the recorded graph, receipts and evidence without new
inference. For a fresh check, from a qtree source checkout on the
original home run `python3 -m benchmarks.phase14.verify RUN_ID`.
This additionally checks current branch tips, parent IDs, file lists,
test digests and counts, then executes the checks again. It requires
the registered project bases and profiles to remain unchanged.
