# Project teams in qtree and Qcodex

See [pull writers and moving a project home](WRITERS.md) for multi-host edits, enrollment and recovery.

## First question

After a completed GPU turn, type `/fanout What are the three requirements?`
in Qcodex 0.176.1. Check the saved turn, machines, prices and scope on the
preview. **Back to chat** leaves it unapproved. The first line has the run
ID. Approve once to let the selected home coordinate the investigation.
You can close the terminal. The home has to stay awake.

| Action | Qcodex |
|---|---|
| Choose the project for this chat | `/projects` or `/project NAME` |
| Return team work to this Surface | `/project local` |
| Check the home or see saved runs | `/team` → **Team runs** |
| Ask only selected readers | `/fanout --on llm-49,llm-60 QUESTION` |
| Ask the CPU on r730 three ways | `/fanout --on r730 QUESTION` |
| Reopen a result | `/result RUN_ID` or select a team run |
| Reuse the same base | **Use this saved turn again** → type the new question |
| Draft the same request manually | `/fanout --from RUN_ID QUESTION` |
| Inspect individual jobs and branches | `/jobs` and `/tree` |
| Request cancellation | `/cancel RUN_ID` |
| Start with an OpenAI lead on a signed-in home | `/fanout --openai QUESTION` |

A run ID looks like `run-0123456789abcdef0123`. The reuse action fills in
the ID and leaves the question blank. Reuse starts at the original saved
GPU turn. It does not append the team's answer to the main chat. Each new
run needs approval. A changed turn or project revision stops reuse. An
evicted remote copy may require another quoted transfer. A missing source
can prevent the CPU continuation altogether.

The default lead is local Qwen. The default readers are the available CPU
groups. Use a short question (up to 350 characters) on a saved turn. A
fresh project brief can be longer. A branch is a short text check, with
the current WebOS limit of 128 output tokens. The lead proposes at least three checks by default. It collects independent findings and asks follow-up questions for
conflicts or missing support. The controller stops on sufficient evidence,
repeated checks or no new evidence. Agreement is weak evidence. Use tests,
source citations or an exact known answer for consequential decisions.

## What gets billed

The approval covers the listed workers, processing rates, permitted copies,
optional preparation, further checks and synthesis. There is no default
overall CC limit. For existing saves a delivery quote is checked again
before execution. A new project turn has no saved size yet. Its preview
shows the price per MiB, rounded up once for each destination. Preparation
is off by default. Choose **Preview with warming** for a separate quote.
A fresh or undelivered checkpoint can only quote preparation after the
save exists. Only choose this option if you accept the metered hold under
the displayed rates. OpenAI usage is separate.

WebOS checks for a matching verified copy before transferring. Same-host
readers use local storage. Remote readers can reuse one transfer for many
branches. Each answer and restore has its own receipt. A GPU save ends
before the new branch instructions. A cold reader has to process those
instructions. A warm reader can reuse them until eviction. The experimental
GPU-prepared side prefix is described in
[the lab](https://github.com/CC-David-CC/app-server-play/blob/main/research/GPU-SIDE.md).
Live runs currently use WebOS parent transfers.

## Project home setup

Each project has one registered home. Give each home its own clone,
WebOS login and installed qtree and Qcodex. Set up a user service on
each machine that will accept work. On systems with user systemd, an
operator can enable linger so logout leaves it running.

```bash
./install.sh
qtree service install
qtree service status
qtree project add example --repo "$HOME/Projects/example" --path README.md
```

From another machine with a configured SSH alias and trusted host key,
link the same name. Adjust the client list and relays in
`~/.config/qtree/fleet.toml` first if needed.

```bash
qtree project link example naked-builder
qtree projects
qtree fanout --project example 'Which requirements are ambiguous?'
qtree jobs --project example
```

The project selection is specific to the current chat. The home receives the
explicit brief, uses the approved paths from its pinned commit and starts a
fresh Qcodex thread. Other chats stay where they are. No SSH agent forwarding
or remote API key copying is required. A relay can be needed again to fetch a
result. Submitted work runs on the chosen home. If that machine sleeps,
work there waits until recovery. No other home takes over its identity.

## CLI and automation

```bash
qtree fanout --thread THREAD_UUID --cpu qwen4-r730-cpu 'What is the batch code?'
qtree approve RUN_ID PROOF
qtree result RUN_ID --json
qtree fanout --from RUN_ID --no-copy 'What is the quality code?'
qtree feedback RUN_ID verify useful
qtree team
```

The preview prints the exact approval command. Use `--json` for Python
subprocesses. The JSON includes evidence, charges and identifiers. Keep
it private. Use `--gpu GROUP` for a fresh thread, repeat `--cpu GROUP`
to select readers, add `--warm` to authorize preparation or use
`--helper HOST` for an independent GPU check on another registered
app-server machine. A helper gets the brief and excerpt. It owns its
thread, uses its own credentials, and returns its finding and settled CC.
A GPU model group and an app-server host serve different purposes.
Multiple homes can lead different projects concurrently.

Each home keeps a private SQLite journal under `~/.local/state/qtree`
or `$XDG_STATE_HOME/qtree`. A process lock protects the executor. A restart
loads existing job IDs before considering further steps. Repeated approval
does not resubmit a run. Ambiguous submissions can pause for inspection.
Check the job IDs and WebOS receipts before starting another run. Cancellation
prevents new steps and asks WebOS to stop outstanding branches. It cannot
undo completed inference, deliveries, Git updates or already incurred costs.
Use `qtree service restart` after upgrading the controller. Existing
assignments remain available via `qtree jobs` and `qtree result`.

`--expect WORD` checks an exact synthetic answer. `qtree feedback RUN_ID
STEP useful` and `incorrect` record operator outcomes. The next assignment
ranks approved readers for that role by (successes + 1) / (examples + 2).
Timing and CC are descriptive. Keep in mind that exact-string fixtures
measure formatting as well as correctness. There is no model training.

## OpenAI and Qcodex

Run `qtree codex` to enable the stdio MCP adapter in one ordinary Codex
session. Ask Codex to use `qtree_preview` with a brief and optional excerpt.
Inspect the returned ID in a separate terminal with `qtree result RUN_ID`.
Only explicit approval queues work. The adapter can check `qtree_status`
and read `qtree_result` for MCP investigations. It has no approval,
arbitrary command, raw chat, project browsing or publishing tool.
Ordinary Codex may ask before calling an MCP tool.

The CLI equivalent is `qtree fanout --lead openai --excerpt 'approved facts'
'question'`. This path uses an ephemeral Codex process on a signed-in home
for planning, validation and synthesis. It passes the approved brief,
selected excerpt and worker findings. It starts a fresh local Qwen
conversation for checks and omits the original chat and repository files
from the OpenAI input. Credentials stay on their original machine.
Review the text before sharing. A pattern filter cannot detect every secret.

## Optional Git delivery

Registration is local to the home. Start with a disposable project.
Use one `--path` per allowed regular tracked file and one `--test` per
fixed command. The combined text snapshot is limited to 16,000 characters.
Changes are small, unambiguous single replacements per file.

```bash
qtree project add demo --repo "$HOME/Projects/demo" --path number.py \
  --test 'python3 -m unittest -q' --remote origin --branch main
qtree fanout --project demo --mode edit 'Correct the rounding error'
```

Read-only is the default. An approved edit creates task branches and worktrees
from the pinned commit, runs the checks in isolated copies with bubblewrap,
and tests the integrated result again. Inspect the resulting commit on the
home. The original checkout stays unchanged. A distributed edit can send task commits to its private exchange. Only an explicitly approved
`--mode publish` run can push to the registered publication destination. It checks
the configured endpoint, destination tip, source cleanliness, ancestry,
allowed files, conflicts, and required checks. A lease guards the approved
remote commit against races. A changed base requires a new review.
Use Git or box-git to exchange committed files. Model state stays with PCC.
