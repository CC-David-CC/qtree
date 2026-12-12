# Workflows on one GPU or a fleet

**Write down the jobs once. Choose where they run when you approve the run.**
For example, ask 100 separate questions about a project. On a single GPU with
one slot, they run in sequence. On several workers, independent questions can
overlap. Each question still has its own input, validation rule, result and
cost history. A final step can check all 100 results in question order.

Finishing first matters in a race. Agreement matters in a vote. Two model
calls can return different text even on one computer. A workflow should say
which differences matter and what evidence it requires.

This release is opt-in. See [live results and limitations](QUALIFICATION.md)
and the [existing team workflow](TEAMS.md).

## Try it from a Surface

Install the same qtree release on your client and project home. Use Python
3.11 or newer on Linux. The local service continues after the terminal closes.
A sleeping Surface can reconnect to an always-on project home.

```bash
python3 -m unittest -q
./install.sh
qtree service install
qtree service restart
qtree flow simulate --template digits
```

In Qcodex, choose a registered home with `/project NAME`, then try
`/fanout --flow digits`. The preview shows the three inputs and zero CC
upper bound. Approve it and reopen the result with `/result wf-ID` on any
client with the same project selected. Use the actual ID from the preview.
For a free manual gate, run `/fanout --flow approval {"ticket":42}`, then
`/result wf-ID` to approve or decline. A manual gate inside a run is
separate from permission to start spending.

| Qcodex command | Effect after approval |
|---|---|
| `/fanout --flow copy-pair` | Two independent GPU requests capped at 200 CC each |
| `/fanout --flow fleet-check` | Paid GPU qualification with 4,600 CC total limit, recovery and a human decision |
| `/fanout --workflow --serial --checks 3 QUESTION` | Run the team investigation with serial reader scheduling |
| `/fanout --workflow --gpu-prepare --checks 2 --on HOST QUESTION` | Prepare a compatible shared prefix once, transfer changed regions, ask independent CPU questions |
| `/fanout --workflow --gpu-prepare --on HOST --from run-ID QUESTION` | Check for the original prepared copy and show whether another preparation is needed |
| `/fanout --workflow --edit QUESTION` | Use isolated project writers and inspect the integrated commit |
| `/result run-ID` | Show the team result, evidence and associated workflow trace ID |
| `/cancel wf-ID` | Stop new admissions and reconcile already submitted requests |

Arguments for team investigations follow this order. Use `--workflow`,
optional `--serial`, optional `--openai`, optional `--edit`, optional
`--gpu-prepare`, then `--checks N`, `--on HOST[,HOST]`, `--from run-ID`
as applicable. The GPU preparation path has the route and single-reader-group
requirements in [TEAMS.md](TEAMS.md). Use the **team run ID** for a follow-up
or cancellation of a team investigation. Only its parent may control a team
trace. Existing commands without these options keep their previous behavior.
Team approvals still specify rates and allowed operations with no total cap.
Use a bounded workflow for a hard CC limit.

## CLI and service

From the home, preview a file or a template. For an enrolled remote home put
`--project NAME` immediately after `flow`. A remote request can select only
a template installed on the home. The approved request stays bound to its
definition, parameters, backend versions, workers, rates and concurrency
ceiling. Nothing runs when a preview is created.

```bash
qtree flow plan --file examples/flows/quorum.toml
qtree flow preview --template digits --params '{"items":["01","02"]}' --limit 1
qtree flow approve wf-ID PROOF
qtree flow list
qtree flow status wf-ID
qtree flow inspect wf-ID --path root/0/1
qtree flow limit wf-ID 1
qtree flow pause wf-ID
qtree flow resume wf-ID
qtree flow signal wf-ID review true
qtree flow cancel wf-ID
qtree flow audit wf-ID
qtree flow --project NAME audit wf-ID --live
```

Use only the controls relevant to the current state. The preview contains
the real `rid` and `proof`. An increase cannot exceed the approved concurrency.
Changes affect future admissions. Already running work can finish. To narrow
placement use `--workers` followed by specific group IDs from the plan.
For paid GPU runs, check both the set of eligible workers and the CC bound.

The home service uses the same typed `team_workflows.dispatch` operations
as the CLI and Qcodex. Install reusable JSON templates in
`~/.config/qtree/templates/NAME.json`. Do not put secrets in templates,
inputs, traces or receipts. Enrolled clients with access to the home can
inspect them. The home looks up templates by name, never by a remote path.
Operator-supplied Python functions, commands, network endpoints and Git
checkouts are available only through explicit application registrations.

## Python

```python
import asyncio
from qtree_flow import Action, Engine, Worker

def square(call, n):
    return n * n

definition = {
    "schema": 1, "name": "sum-squares", "version": 1,
    "root": {"op": "sequence", "steps": [
        {"op": "map", "count": 100, "body": {
            "op": "task", "use": "square", "validate": {"schema": "integer"}}},
        {"op": "reduce", "collect": "sum", "validate": {"exact": 328350}}
    ]}
}

async def run():
    with Engine(workers=[Worker("local", slots=4)],
                actions={"square": Action(square, repeatable=True)}) as e:
        preview = e.preview(definition, limit=1)
        # Show the scope and proof in your application before approval.
        e.approve(preview["rid"], preview["proof"])
        result = await e.run(preview["rid"])
        assert result["state"] == "completed"
        print(result["result"]["value"])

asyncio.run(run())
```

Use a larger execution limit on the next preview to allow overlap. A worker
is a capacity and placement description. An adapter implements its transport.
The default Python action runs at the home. Naming a worker cannot turn a
local function into a remote program. Register a remote endpoint or an
app-server adapter for remote work. A Python owner calls `run` again on
restart with the same trusted registrations. `execute` combines preview,
approval and execution for a trusted caller. `plan` does no work or dispatch.
Simulation uses adapter fixtures or echoes and never authorizes inference.

## Definition reference

A definition has `schema: 1`, an identifier `name`, positive integer
`version` and one `root` node. Optional keys include `params`, `workflows`,
`limit`, `max_tasks`, `priority`, `timeout`, `budget_cc` and `description`.
Use JSON, TOML or YAML with optional PyYAML. All parse into the same
schema checked by `qtree_flow.document`. Bump the version on edits.
The definition hash also changes. The journal keeps the approved definition.

Use `{"$":"item"}`, `{"$":"steps.extract.value"}`, `{"$":"last.state"}`
or `{"$":"params.question"}` for data. `{"text":["Read ",{"$":"item"}]}`
joins text. `{"literal":...}` quotes data. Expressions have no Python evaluation.
Conditions support `eq`, `ne`, `lt`, `le`, `gt`, `ge`, `in`, `truth`, `and`,
`or`, `not`. Nodes may have `id`, `role`, `weight`, `when`, `validate`,
`budget_cc` and a timeout in seconds.

| Operation | Contract |
|---|---|
| `value`, `task` | Resolve a value or pass `input` to a registered action named by `use` |
| `sequence`, `pipeline` | Ordered steps. Each sees `prev`, `last` and earlier named steps. Stop on rejection |
| `graph` | Unique child IDs, explicit `needs`, optional `return` step. Dependencies must pass first |
| `parallel`, `race` | Independent step list. Race defaults to first valid and cancel pending |
| `map`, `fanout`, `scatter`, `foreach` | Run `body` for each of `items` or integer indices from `count`. Items and results retain logical order |
| `broadcast`, `partition` | Distribute a common `input` or split items into `parts` contiguous slices |
| `fanin`, `join`, `barrier`, `gather` | Join the preceding group or a value array in `from`. Gather includes failures as records. Use `using` for a combining operation |
| `merge`, `reduce` | Reject conflicting object keys or aggregate values. A custom reduction uses `input` as seed and passes `prev` and `item` to `using` |
| `workflow` | Call a local named definition in `workflows` with a new input. Optional `depth` tightens the recursion bound |
| `branch`, `condition`, `switch`, `route` | Choose `then` or `else` by `if`, or select a named case by `on` with optional `default` |
| `loop`, `until`, `retry` | Bounded body using `max` or `attempts`. For stable task identity across retries use a task's `retry` count and `backoff` |
| `machine` | Bounded `max`, initial `start`, named `states`. Each runs `do`, then ordered predicate `rules` with `goto`, then an `on` event map |
| `fallback`, `compensate` | Run `otherwise` on selected failure outcomes, or record `undo` while retaining the original failure |
| `signal`, `wait`, `pause`, `approve` | Named durable signals. Wait uses either a signal or a time interval. Approval requires a Boolean true |
| `checkpoint`, `snapshot`, `restore`, `fork` | Save an immutable named data artifact, read it or start a body with the saved input |
| `terminate`, `cancel` | Return the selected state from a control sequence or request run cancellation |

Machine targets include `$done`, `$failed`, `$cancel` and named states.
Transition rules may inspect `iteration`, `last`, `prev`, `elapsed`, `charged`,
`reserved`, `remaining` and `available`. Adapter events can report changed
dependencies. The engine checks graph structure before execution, bounds
recursive depth at 32 and limits one run to 100,000 journaled nodes.

### Acceptance and verification

A successful call can return a wrong answer. A validated answer might
still disagree with other workers. Exact agreement on wrong data remains
wrong. Use `validate` on results and `accept` on collections.

* Use `first_success` only when finishing is sufficient. Use `first_valid`,
  `any`, `all`, `{"minimum":3}`, `{"quorum":3}` or `{"percent":80}` for
  threshold decisions. Three of five means three acceptable results.
* `majority`, `consensus` and `{"weighted":70}` require matching canonical
  JSON values. The electorate includes missing and rejected participants.
  `required`, `workers` and `roles` take lists of IDs. `best` and `cheapest`
  wait for the remaining candidates.
* Combine policies or validators with `and`, `or` and `not`. Validators include
  `exact`, `nonempty`, `schema`, `custom`, `confidence`, `tests`, `evidence`,
  `model` and `human`. The schema subset supports JSON types, required keys,
  properties, additionalProperties, items and enums. Evidence, tests and
  scores come from trusted adapters. A model opinion provides no independent proof.
* `collect` includes `values`, `records`, `winner`, `first`, `last`, `count`,
  `sum`, `mean`, `min`, `max`, `unique`, `concat` and `merge`. A threshold
  freezes its qualifying set. A subsequent join may inspect the drained group.
* `outstanding: drain` finishes the group. `cancel` stops further dispatch
  while reconciling admitted work. `continue` lets downstream steps proceed
  and journals unfinished work. Final completion waits for settlement.

### Placement, spending and recovery

A single task defaults to `select: one`. `many` takes a count. `all` selects
every matching worker, while `eligible` takes a snapshot of free workers.
`weighted` samples without replacement using the approved worker weights.
A workload with 100 questions should use `map` even when there is only one
eligible worker. Use selection when the number or identity of participating
workers itself matters.

The `resources` object can constrain `workers`, `hosts`, `avoid`, processor,
model, context, memory, disk and required capabilities. `affinity` and
`anti_affinity` are host preferences. Use `avoid` for a hard prohibition.
Use `distinct: true` for distinct hosts in a multi-worker selection.
`local` names a cached checkpoint. `objective` chooses economy, latency,
throughput, quality, reliability, locality or balanced. The optional
`weights` object changes the mix. Ranking uses the operator's registered
costs, resource estimates, matching checkpoint IDs and completed action
statistics. These are estimates. Capacity and CC admission are transactional.
A home rotates occupied slots between waiting projects and runs. Other
homes share WebOS admission controls, with separate local scheduling histories.

GPU discovery requires both an eligible Qcodex group and a host allowed by
`inference_hosts` in the home's fleet configuration. Older configurations
default to the host names in `readers`. An empty list disables GPU dispatch.
The launcher registry is checked again before each request. Qcodex retains
the API key. A supply change outside approved scope requires review.

Set `budget_cc` on the workflow or a stage, `task_cc` across a task's
attempts and `max_cc` per attempt. For the metered `generate` action,
qtree sends `webos_max_cc` to the server. The WebOS meter checks it
before authorizing computation. Deploy the [ceiling migration](https://github.com/CC-David-CC/WebOS/tree/webos/chat-cache/scripts/webos_inference)
first. Unbounded WebOS generation uses the service maximum of 2,400,000 CC
for local admission. An unknown upper bound is displayed explicitly.
A budget event can take a fallback branch or wait for a human decision.
A new spending boundary requires a new approved preview.

The home records each dispatch before doing work. A coordinator lock,
heartbeat, attempt lease and stable operation ID protect recovery. A silent
worker can still be processing a paid request. A timeout invalidates a late
answer and retains the receipt. A disconnected paid action with unknown
outcome stays reserved and paused. Use `inspect` and `audit` before resuming.
For `generate`, recovery only reads WebOS usage. If the reply was lost
before it could be saved, a confirmed cost may have no usable output.
If no receipt exists, preserve the run and investigate the backend. Never
clear the journal to force another attempt.

`audit` checks local integrity and conservation, including failed work.
`audit --live` additionally reads turn usage for independent WebOS generation.
The returned `matched_turns` counts only those calls. A project investigation
aggregates backend receipts by stage. Inspect its parent team record for
model turns, copies, preparations, writers and tests. External OpenAI usage
is separate. The engine records supplied storage counters and rates but does
not create a recurring storage charge.

### Adapter contracts

* `Action(execute, capability, quote, recover)` receives a `Call` and JSON
  input. The function may be synchronous or asynchronous. A trusted quote
  returns a nonnegative integer upper bound before dispatch. A paid adapter
  must enforce the bound and return an `Output` with receipt ID and actual CC.
  Use `call.mark` to save external IDs. Reconciliation looks up the original
  operation. Set `repeatable` only for free operations safe to run again.
* `Refused` means no effect was dispatched. `Unconfirmed` retains capacity
  and budget. Unknown exceptions on nonrepeatable operations fail closed.
  Use stable, versioned registrations for actions and pure custom validators.
* `command` registers fixed arguments and a fixed working directory.
  A test registration additionally records exit status and evidence.
  `git_read` limits reads to a pinned commit and listed paths. `endpoint`
  pins an application URL and sends the attempt ID as the idempotency key.
  An endpoint still needs its own durable deduplication and recovery.
* `qtree_flow.backends.qcodex_thread` starts a read-only app-server thread.
  `codex_readonly` uses a fresh externally authenticated OpenAI Codex process.
  Only opt into that adapter for approved inputs. `model_review` accepts
  structured model judgments. External-rate adapters refuse hard CC budgets
  that their backend cannot enforce.
* `team_flow.Project` binds the approved parent, preparation, reader,
  review and evidence or integration actions to the existing team controller.
  The home owns tickets, validation and receipts. Writers pull assignments,
  run isolated Git worktrees and tests, then send commits through box-git.
  Only an explicitly approved publish run may update its destination.

A workflow checkpoint stores JSON data or immutable handles. PCC owns the
actual model state. Reusing prepared instructions checks the previous turn,
model, receiver, transfer ID, installed generation and prefix. WebOS pins
the generation for the active reader. Independent children restore this
shared input and generate separate answers. Expired inputs require another
preview. No silent repurchase or automatic long-context recomputation occurs.

### Move or roll back

1. Stop new submissions and wait for external work to settle. Pause ordinary
   workflows at a safe boundary. Finish team investigations or resolve
   uncertain receipts first. Check `qtree project move-plan NAME`.
2. Follow [the project move procedure](WRITERS.md). Pack to a private
   directory on the old home, verify the archive digest, restore on the
   new home and activate only there. Repoint clients. Reinstall the same
   adapters and templates and check the new home's allowlist. Test a paused
   run before putting the old disk away.
3. The archive carries project-specific workflow state, artifacts, events,
   snapshots and receipts with the Git bundle. Previous team histories are
   read-only. Host credentials, running app-server processes and PCC cache
   files stay on the original machine. A changed adapter or worker scope
   stops recovery. Do not activate both copies.
4. To disable the experiment, stop submitting `--workflow` and `--flow`
   requests. Drain, audit and pack first. Save the old target of
   `readlink -f ~/.local/bin/qtree` before installing a new release.
   To switch back, stop the user services, atomically replace the qtree
   symlink with that saved target, then restart the previous services.
   Preserve the private workflow database with its WAL when services are
   stopped. A legacy binary can run the original commands but cannot
   continue a v1 workflow. Restore a compatible release before resuming one.
