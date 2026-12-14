# Qtree Desk and supervised project jobs

Start with [Basic projects](BASIC.md) to work in a new folder and test your saved files.
Choose [the guided Hello lesson](examples/hello/README.md) to try a supervised
change on a separate branch. Use `qtree desk --project NAME` to open a Basic
**Overview** or a team project's **Source** view directly.
The project must already be registered or linked on that computer.
The option changes the starting view only. It grants no extra permissions.

Use `qtree desk` on a Surface. Chromium opens **Projects**. Select **Fleet**
for server activity. For a team job, choose a team project in the sidebar,
then **Jobs** or **New job**. The project home owns the
workflow even when the browser closes. The local browser service stops
on Ctrl+C or after eight hours. Use `--hours 24` for a longer session.

For a local team project, the operator's **Source** view shows the checkout
folder and the path of the selected file. It reads the saved Git revision.
Unsaved edits and uncommitted changes can differ from that view.
**View source** inside a job shows the job revision, which may exist only
in Git. Agent sessions and linked projects omit local paths.

If the terminal stops, a Chromium window can still show the last page.
Open a fresh Desk window and check **Jobs** before submitting again.

### Guided first change

On a newly registered [Hello project](examples/hello/README.md), choose
**Fix the spelling** from Source or Jobs. In Qcodex enter `/project hello`
on the home, or open `/team` with the project selected. Both clients use
the same saved proposal. **Keep for later** or **Back to chat** keeps the
preview. **Approve and run** checks an isolated branch. A result can
be opened again without repeating the work.

A project owner can opt a new project in using the top-level `starter`
object in [the sample profile](examples/hello/profile.json). Its title,
file, original text and replacement come from the owner. Use a short,
single-line change with exactly one match in a registered fix target.
The normal test, file scope, revision and approval checks still apply.
Tests, new files, automatic diagnosis and installation profiles are
excluded from the shortcut. Ordinary projects retain the manual form.

Desk groups locally registered guided projects first. If one is registered,
**Open hello** (or its project name) takes you there from another project.
The refresh control reloads the list without switching an existing selection.
The project and home are visible when reviewing a change.

## Which interface does what?

| Interface | What you control |
|---|---|
| Desk, running locally in Chromium | Host and worker activity, RAM and disks, dedicated app servers, supervised previews, job approval, pause, resume, cancel, test evidence, placement and separate installs |
| Qcodex | Select a project with `/project NAME`, then use `/team`, `/result RUN_ID` and `/fanout QUESTION`. The same home keeps the records. |
| `qtree code` | Register trusted profiles at the home. Submit exact edits, examine the map, approve a preview by digest and replay the results. |
| `qtree flow` and `qtree harness` | Define and exercise the deterministic workflow and its acceptance rules. |
| Codex or a human lead | Prepare exact edits for a named base revision. The supervised workflow never escalates to an outside model on failure. |
| Dedicated Codex and Qcodex app servers | Open a job thread with the saved sandbox and approval settings. No inference is required for placement. |
| WebOS and PCC | Provide model availability, inference, charges and cache operations. A model worker is independent of the app server and Git checkout. |
| Git | Hold tested branches at the home. Copies use separate detached worktrees on registered clones. |

### Current model permissions

* **Research** finds matching lines in registered sources. The controller
  ranks at most 14 lines. One approved GPU reader can select up to three
  IDs. A response must be one JSON object, optionally in a single JSON
  code block. The home resolves the IDs back to the original bytes, path
  and line. A valid selection proves the lines exist. A human must still
  judge relevance. Missing matches cause zero model calls. Invalid output
  gives an inconclusive result without an automatic retry.
* **Review** uses changed project files and related references and runs
  the registered checks. Start **Review branch** from a tested result
  when the base has no comparison commit.
* **Fix a bug** requires an existing failing check or a registered expected
  outcome. **Build a feature** requires a passing baseline and registered
  checks or examples. A lead supplies one unique replacement per selected
  file. The controller checks the base, applies the exact changes and runs
  the registered tests in isolated snapshots. Delivery creates a local
  `task/RUN_ID/tested` branch. There is no automatic merge, push or install.

These defaults cover new Qcodex **project** jobs. Existing jobs retain
their recorded policy. Local chat and explicitly requested team, flow and
harness experiments have their own policies. Use `/fanout --lab --build
--auto DESCRIPTION` or `qtree code --project NAME build --lab --auto
DESCRIPTION` to opt in to earlier planning experiments. A model change
alone never enables planning or editing in supervised jobs.

## Try an exact edit

Register the project and its profile on the home. For a disposable Number
Lab checkout containing the exercise files, add the optional `install`
object below to `examples/code/number-lab.json` and save the result as
`profile.json`. Set Git's user name and email for the account before
starting. Qtree uses Git's configured identity and honors repository
overrides.

```json
{
  "install": {
    "name": "numbers",
    "files": ["maker.py", "checker.py"],
    "checks": [
      ["python3", "-m", "compileall", "-q", "."],
      ["python3", "-c", "import maker;assert maker.make(3)==[0,1,2]"]
    ]
  }
}
```

```sh
qtree project add number-desk --repo "$HOME/Projects/number-desk" --path maker.py
qtree code --project number-desk register profile.json
```

Use **New job → Fix a bug** in Desk. The CLI alternative accepts a JSON
file. Replace the base below with the full commit shown by registration.

```json
{
  "kind": "fix",
  "brief": "Repair the Number Lab exercise",
  "base": "FULL_COMMIT_ID",
  "edits": [
    {"path": "maker.py", "old": "n + 1", "new": "n"},
    {"path": "checker.py", "old": "==", "new": "!="},
    {"path": "guide.txt", "old": "is 1.", "new": "is 0."}
  ]
}
```

```sh
qtree code --project number-desk submit edits.json
qtree code --project number-desk approve RUN_ID PROOF
qtree code --project number-desk status RUN_ID
qtree code --project number-desk replay RUN_ID
```

Use `part` to choose a single registered target if the entire suite can
pass with only that change. Exact changes are limited to 16 files and
48 KB. The tests, commands, target directory and approval digest come
from the home. A profile for the older automatic or coordinated labs
may need a separate ordinary fix or build profile for supervised edits.

### Separate install

A registered bundle contains the exact tested application sources. For
the example, the isolated checks compile Python bytecode and run a smoke
assertion. The delivered files are the verified sources. The build result
records SHA-256 hashes for each file and the whole manifest. Choose
**Review install**, inspect the previous version, tested commit,
destination and digest, then use **Approve install**. In the CLI, run
`qtree code --project number-desk install RUN_ID` to create a second
preview and approve that new ID and proof separately.

Activation verifies the source and target again and atomically switches
`current` under the home account's
`$XDG_STATE_HOME/qtree/installed/PROJECT/NAME`. The default state directory
is `~/.local/state`. Older versions remain available. This prototype
accepts only a registered user-local bundle. It has no control for
arbitrary shell commands, packages, privileged installs or service restarts.

## Session permissions

The first app-server assignment saves a permission preset for that job.
Desk sends it at thread startup, verifies the returned sandbox, approval
policy and working directory, and keeps the confirmed preset at the project
home. A move, release, restart or rebind preserves that choice. A pending
move keeps the choice from its preview. If a destination cannot honor it,
Desk refuses the move. An existing assignment from an older release
remains read-only.

| Preset | Codex sandbox | Approvals |
|---|---|---|
| Read-only | `read-only` | `never` |
| Workspace write | `workspace-write` | `on-request` |
| YOLO | `danger-full-access` | `never` |

To allow all three and default new job sessions to YOLO, run
`qtree desk --default-access yolo` locally on the project home and
participating hosts. The setting is private to each host account.
Unconfigured hosts allow only read-only. The initial selector offers the
presets available on both machines, with the highest permitted one selected.
Use `qtree desk --default-access workspace-write` or
`qtree desk --default-access read-only` to lower the ceiling. This does
not change a running thread.

**YOLO gives the thread full access as the host user without Codex
permission prompts.** This includes files beyond the project. Use it
only for trusted jobs. Desk still requires separate approval for its
install action. That workflow check cannot contain arbitrary commands
run under an unrestricted account. The preview-only browser role and
unrelated terminal settings stay unchanged.

Desk records what the app server confirms at startup. Later thread
status reads do not report the sandbox and approval settings. Desk
does not import permission changes made outside the controller.

## Host setup and placement

Install the same qtree release and project tools on each enrolled host.
Install the web socket dependency in the environment used by qtree for
app-server control. The portable option for these Linux hosts is the pure
Python `websockets-15.0.1-py3-none-any.whl` in
`~/.local/share/qtree-tools/desk/`. The probe checks its pinned SHA-256
before import. The wheel can be obtained with
`python3 -m pip download --no-deps --only-binary=:all: --platform any
--implementation py --abi none --python-version 3.11 websockets==15.0.1`.
The host also needs a user systemd session and the corresponding
`codex` or `qcodex` command. Use **Fleet → Manage** to start or stop
dedicated transient services. Existing terminals and externally managed
servers remain outside these controls.

### Using one machine for app servers and inference

List the same alias in both `clients` and `inference_hosts` in each
participant’s private `~/.config/qtree/fleet.toml`. A deployment with
three Surfaces, a project home and three inference machines can use
these two settings alongside its existing relay and reader definitions.

```toml
clients = ["surface16-1", "surface16-2", "surface13-8", "naked-builder", "llm-49", "llm-60", "r730"]
inference_hosts = ["llm-49", "llm-60", "r730"]
```

Follow [shared enrollment](WRITERS.md) with the full client list and
use the hostname pin for any alias that differs from the system name.
Restart the qtree services and reopen Desk once the configuration is in
place. Check `qtree access health`, `qcodex doctor` and `codex login status`
on the new hosts. Keep credentials outside Git.

**Fleet** shows the machine in both sections. **Manage** controls
dedicated app servers. The **Inference pool** shows WebOS workers.
Both sections share one RAM and disk reading for that machine.
Starting or stopping a dedicated app server leaves its PCC services alone.
Desk membership grants shared project authority. A separate checkout
registration enables placement for each selected project.

### Register a checkout

Link the project on each client and enroll an existing clean clone at
the same commit. Run the enrollment command on the home too. Supply
the same trusted profile on each machine.

```sh
# Clients only
qtree project link number-desk naked-builder

# Each participating host, including the project home
qtree desk --enroll number-desk --repo "$HOME/Projects/number-desk" --profile profile.json
```

**Placement** accepts a drag onto a host or a keyboard-accessible button.
The preview reports eligible clean clones, the destination path, the
previous copy, the server instance and the additional CC. A request can
be queued before normal approval. It waits until the job produces a
verified commit. A move after approval requires no second approval or
model call. A failed, stale or ambiguous handoff leaves the source intact.
Check the current placement after a connection failure before retrying.

| Choice | What changes |
|---|---|
| Copy only | Reconstruct the tested result on another registered clone. Leave the active location unchanged. |
| Move and keep a copy | Activate the verified destination and mark the former Desk worktree inactive for a possible return. |
| Move and clean up | After switching, remove the previous Desk worktree only if still clean and unused. An original checkout and its branches are always protected. |
| App server only | Open or reuse a thread with the original job permissions. The active files stay in place. The directory stays at its current host. |
| Working directory and app server | Put both on the chosen compatible host. |
| Release session | Unassign the idle thread so its dedicated server can be stopped. |

The home keeps the run ID, approval, receipts and tested branch. The
destination reconstructs the exact edits and fixtures from the enrolled
base, verifies the Git tree and commit, and repeats registered checks.
Only supervised, zero-CC fix and build jobs based directly on the enrolled
revision qualify. A preview never causes an unapproved job to run.

A server handoff leaves existing conversations, terminals, credentials,
PCC state and live turns in place. When the verified worktree and the
server are on the same host, the thread opens in that worktree. If
the files are remote or only a tested branch exists, the thread opens
in a private folder containing `job.json` with the job reference. Desk
does not mount remote files. Choose **Working directory and app server**
to edit the verified copy locally. An idle ephemeral thread can
unload. Its assignment survives and the controller can open a fresh
thread on the next bind. A busy or unobservable thread blocks handoff.
The project home continues to perform the original build. Files can move
once the result has passed. To relocate the home itself, follow the
[project migration guide](WRITERS.md).

Copies live under the private qtree state directory in `copies/RUN_ID`.
Their active flag and last-use time are stored on the owning machine.
Every ten seconds the running home service checks for pressure. Below
1 GiB free it considers inactive copies oldest first. Placement also
checks before creating a copy. Changed, ignored or untracked files,
unexpected links, a changed HEAD and detectable open files or working
directories prevent removal. Cleanup uses ordinary Git worktree removal
without force. Low-space checks apply only to Desk copies. Model caches
and installed releases have independent lifetimes.

## Operator and agent sessions

`qtree desk` binds a fresh loopback port. Keep its URL private. Use
`qtree desk --agent --no-open` for an independent session that can inspect
the fleet, search approved sources and prepare job previews. The agent
API refuses approvals, cancellation, installation, server control and
placement changes. A browser agent operating the **operator** tab has
operator access. A user with a full local shell can use other tools.
This is an internal single-operator prototype.

Live polling runs every nine seconds while visible. Session counts only
include loaded threads on responding Unix sockets. A terminal with no
observable endpoint has unknown activity. The UI shows short thread
identifiers and status flags. It does not display messages or account keys.
Host gauges measure available RAM and free space on the home filesystem
and selected Linux data mounts. Worker prices come from WebOS discovery.

## When local models improve

Keep permissions explicit. First qualify a new model on evidence selection,
then independently test suggested edits against registered checks in lab
mode. Compare false acceptances, missed failures, elapsed time, CC and
interventions. Only enable the next capability after a deliberate policy
change. Keep scheduling, approvals, retry limits, Git verification and
activation in the controller throughout.

### Browser check

With `playwright-core` available to Node and Chromium installed, run
`CHROMIUM="$(command -v chromium)" node examples/desk-smoke.cjs`
from the repository. Set `CHROMIUM` to a standalone Chromium binary if
the distribution launcher does not support automated sessions. The check
starts its own agent session, opens each responding host's details, verifies
the absence of service controls and checks the guide at a narrow viewport.
It leaves jobs and app servers unchanged.
