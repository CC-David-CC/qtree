# Let software manage the workflow

Give qtree a job and a rule for checking the answer. It picks an eligible
recipe, prices the work, waits for approval, asks the workers and applies
the checks. A worker can supply an answer. Only software can start the
next step, spend the approved budget or decide that a result passes.

**Start with addition.** Two workers answer the same problem. qtree checks
each response is an integer, recomputes the sum and requires two correct
matching replies. One worker can handle both requests in sequence. The
checks stay the same.

[Measured results and scope](HARNESS_RESULTS.md) ·
[Versioned recipes](examples/harness/recipes.json) ·
[Execution engine](WORKFLOWS.md) · [Regression tests](test_harness.py)

## Try it in Qcodex

Use an enrolled project home with the current qtree release and service.
Choose the project with `/project NAME` and enter the following command.

```text
/fanout --harness {"category":"verify","inputs":{"a":6,"b":11}}
```

Review the inputs, placement, acceptance and retry rules. The built-in
Python worker costs **0 CC**. Choose **Approve workflow**. Look for
**Verified answer 17** and the checks for both responses. Use
`/result wf-…` on the same project to reopen the result. The project
home owns the journal and keeps working when the client sleeps.

To request live inference, include the exact groups you approve. Adapt
these example names to your eligible GPU groups.

```text
/fanout --harness {"category":"verify","inputs":{"a":19,"b":4},"workers":["qwen4-llm-49-gpu","qwen4-llm-60-gpu"]}
```

This second command **can spend CC after approval**. The current recipe
caps each live attempt at 500 CC and the run at 3,000 CC. Two rounds of
two requests can actually dispatch at most four paid requests. The
displayed ceiling is conservative. Verify the displayed rates. A change
in a worker or its rates can pause a run. A request never buys a new
checkpoint, a transfer or a warm-up behind the scenes.

A tie between eligible recipes shows choices. Pick a version and review
the new preview. If no recipe fits, inspect the selection reasons. Only
`addition@1` ships with qualification evidence. The production channel
starts empty. Explicitly opt in to this harness. Existing `/fanout`,
`--workflow`, `--flow`, Codex app-server tools, PCC cache commands and
Git writer jobs keep their existing behavior, including any existing
model-assisted team planning.

## CLI and service

On Linux with Python 3.11+ and Git, run `./install.sh` from the checkout.
On a new home use `qtree service install`. Restart an existing coordinator
with `systemctl --user restart qtree` after changing releases. Check
`systemctl --user is-active qtree`. Install matching releases on clients
and homes. Use the existing [fleet configuration](FLEET.md) and enrolled
transport. The offline library and benchmarks need neither a service
nor a WebOS key.

```bash
qtree harness catalog
qtree harness plan '{"category":"verify","inputs":{"a":6,"b":11}}'
qtree harness preview '{"category":"verify","workflow":"addition@1","inputs":{"a":6,"b":11}}'
qtree harness approve "$RID" "$PROOF"
qtree harness status "$RID"
qtree harness inspect "$RID"
qtree harness replay "$RID"
```

Use `rid` and `proof` from the reviewed preview. Repeat the same
`--project NAME` **before the subcommand** on every call to use a remote
home. A selection that requires a human or fails eligibility returns a
`record` instead of a runnable ID. Use `qtree harness explain "$RECORD"`
to reproduce its inputs and rules. A successful selection is recorded
under `scope.context.selection` in the preview and full trace. Pin an
exact `workflow` or use the highest priority eligible match. The
`channel` field supports `qualified` and `production`.

Use the same project service from Python. This example requests the
free reference worker. Keep the approval call in a separate application
event handler invoked after the user reviews the ticket.

```python
from qtree_harness.service import submit, approve, result

async def preview_job(project):
    return await submit("verify", {"a": 6, "b": 11}, project=project)

async def on_user_approval(ticket):
    if ticket["state"] == "preview":
        await approve(ticket)

async def read_job(project, rid):
    outcome = await result(rid, project)
    if outcome["status"] == "verified":
        return outcome["value"]
    return outcome["state"], outcome["status"], outcome["reason"]
```

The service uses the existing project-scoped flow endpoint. Enrolled
clients submit structured requests and choose registered versions.
They cannot upload recipes, attach checkpoint credentials, register
actions, run shell commands or promote releases through this endpoint.
The home and enrolled peers are trusted operators. Keep a separate home
for mutually untrusted tenants.

## Embed the controller without a service

The library is the authoring interface for local experiments, including
unqualified candidates. Supply a release allowlist for a restricted
application. An empty allowlist permits no runs. Calling `approve` in
this example deliberately authorizes only the free local worker.

```python
import asyncio
import tempfile
from qtree_harness import Harness
from qtree_harness.releases import shipped

async def demo():
    with tempfile.TemporaryDirectory() as directory:
        h = Harness(directory, releases=shipped())
        ticket = h.preview("verify", {"a": 6, "b": 11})
        assert ticket["state"] == "preview"
        assert ticket["scope"]["costs"]["upper_cc"] == 0
        rid = ticket["rid"]
        h.approve(rid, ticket["proof"])
        await h.run(rid)
        return h.result(rid)

print(asyncio.run(demo()))
```

For a persistent application, give it a private, owner-only directory
and keep the run ID. Restart with the same registered adapters and
approved resources. `Harness.run` re-enters the journaled graph.
The built-in project service polls runnable jobs on your behalf.

## Add an application

Start from the [recipe library](examples/harness/recipes.json). Each
version pins a closed input schema, optional equality predicates,
priority, resource filters, execution settings, recovery and stages.
The registry rejects duplicate versions and unknown controls. Use
`Registry([recipe])` and pass it to `Harness`. A trusted, pure Python
worker can be registered with
`python_action(my_function, version="my-adapter-1")`. The function receives
a task dictionary and returns JSON-compatible data. Give changed code a
new version. Keep network or irreversible effects in trusted, explicitly
priced actions with durable reconciliation. See
[the independent application example](test_harness.py) in
`test_cross_application`.

| Template | Example and independent check |
|---|---|
| Extract | Read a keyed line and match its line number, quotation and value |
| Transform | Uppercase text and compare SHA-256 against an application-supplied digest |
| Investigate | Ask independent readers for grounded findings |
| Verify | Recompute arithmetic, count red pixels or check a file payload |
| Compare | Determine the larger integer or a tie |
| Review | Locate the known defect in a small addition program |
| Implement | Produce a correction in an isolated Git fixture |
| Test | Check compilation, permitted syntax, behavior and commit scope |
| Revise | Replace a faulty implementation and apply the same gates |
| Integrate | Combine ordered parts and match the expected digest |
| Report | Return checked content or reproduce a verified prior result |

The examples are small contracts. `research@1` and `repair@1` compose
stages. Only a verified result becomes the next stage's `prior` input.
The engine can express general [fan-out, joins and state
machines](WORKFLOWS.md). This harness compiles a bounded, sequential
list of stages with independent answers within each stage.

The application supplies authoritative inputs, source text, expected
values and hashes. Source matching proves that a unique value appears
in the supplied source. It says nothing about whether the source is
trustworthy. File checks compare supplied bytes and an approved path.
The worker cannot use the path to read the host. A schema by itself
leaves a result **unverified**. An exact match, citation, arithmetic
check, prior-result match, trusted digest or project check provides
substantive evidence. Agreement alone cannot make a wrong sum pass.

The code fixture accepts a small set of arithmetic ASTs. It compiles
the proposal, tests the permitted operation on four vectors, checks
the one-file Git diff, parent, committed contents and object integrity
in a temporary repository. It never imports a proposed program. The
journal retains the patch and commit evidence. The temporary checkout
is discarded. Continue using [enrolled Git writers](WRITERS.md) for
real project commits. This exercise cannot certify an arbitrary codebase.

### Scheduling and recovery

`copies` counts independent requests. `agreement` is the number of
matching, passing replies required. `distinct` requires different
worker IDs per round. `concurrency` bounds running calls and can be
one. qtree rotates through sorted eligible IDs, optionally preferring
workers with a parent. It records the order, actual dispatch, slot
capacity, memory, disk, context requirements, reservations and
receipts. Workers with unknown resource capacity cannot satisfy a
positive declared minimum. Resource declarations are admission controls.
Use OS limits for hard containment.

A recipe can omit a recovery rule to stop earlier. Each retry is
another bounded round of requests, including any that already passed.
The scheduler uses only the approved inventory. Each round counts
against the original budget.

| Condition | Controller decision |
|---|---|
| Verified | Continue, or wait for an explicit human gate if the recipe requires one |
| Malformed | Retry with formatting guidance |
| Incorrect | Request an alternative solution |
| Conflicting | Use a fresh independent worker when available, otherwise seek review |
| Failed or unavailable | Rotate eligible workers within the approved pool |
| Insufficient budget | Pause and require a new preview for more spending |
| Unknown charge or external effect | Keep the reservation and reconcile the original attempt |
| Unresolved | Pause for review, or finish unsuccessfully if review was disabled |

Use `pause`, `resume` and `cancel` with a run ID. Use
`qtree harness signal "$RID" "$KEY" true` for a displayed review key.
A required approval may also be declined with `false`. Acknowledging
a rejection or a budget pause closes the run without accepting its
answer. Never create a replacement job to get around a pending charge.
Inspect the original job and use `qtree flow audit "$RID" --live` for a
live WebOS run. Resume uses the saved attempt and receipt. A missing
durable answer or unverifiable receipt can leave the operation paused
for manual reconciliation.

Read `status` separately from execution state. **Verified** means all
required gates succeeded. **Rejected** means a checked answer failed.
**Unverified** means evidence was insufficient. **Inconclusive** means
the controller cannot decide, for example during an unresolved conflict,
pending bill or approval. Consume only the top-level verified value.

Offline replay reads the saved policy, inventory, assignments, raw
replies and receipts. It recomputes selection, the graph, validations,
votes and recovery targets, and checks accounting. It can re-create a
temporary Git fixture. It never dispatches inference. Replay a settled
run after it finishes or reaches a decision pause. Inspect active or
unsettled work instead. Hashes detect inconsistencies. The journal and
release files must remain under trusted operator control. Keep real
inputs, prompts, invoices, thread IDs and journals private.

### Existing PCC checkpoints

The operator library `qtree_harness.live.connect(directory, ids,
parents=...)` accepts approved GPU IDs and CPU continuation readers.
Each CPU entry maps its exact group ID to the original synthetic user
prompt, assistant answer, thread, turn and current CPU quote. The
adapter rechecks the offer, rejects changed or missing parents and
uses a new fork with a capped WebOS request. Use immutable dedicated
parents. [The live proof](qtree_harness/prove.py) shows the entire
sequence including separately authorized parent creation. Ordinary
harness service clients currently have Python and GPU choices. Attach
CPU parents only on the operator side. Keep the existing Qcodex
transfer and preparation controls for user conversations.

### Qualification, promotion and rollback

The local release ledger stores immutable version history, ABI,
thresholds, dataset fingerprints, measurements, limitations and live
proof digests. Use a new version for a changed recipe. Add development
and qualification cases under the recipe ID before qualifying a new
application. The default policy requires known positives, negatives,
recovery cases and the full hardware matrix. Both suites must meet
the policy. A wrong verified answer, a missing required measurement
or a regression on a protected metric blocks release.

```bash
qtree harness release draft --recipe candidate.json --policy policy.json
qtree harness release advance --key addition@2
qtree harness release advance --key addition@2
qtree harness release advance --key addition@2
qtree harness release history
```

The first three advances validate the definition, run development
simulation and grade held-out cases. Next pass one `--live DIRECTORY RID`
pair per actual run to the fourth advance. It reconciles the exact
version and real WebOS receipts. The fifth advance checks qualification.
See [example policy and evidence](examples/harness/qualified-addition.json).
Supply just the nested policy object as the policy file. Omit the option
for the strict defaults.

Approval and production are **two separate operator actions**. Each
requires `release advance --key ID@VERSION --proof DIGEST` with the
digest of that version's previous state. Review history after each
transition. No benchmark promotes a version. Select production through
the request's `channel`. The shipped qualified example is available
without changing any production routing.

Use `release rollback --key ID@OLDER --proof LATEST_HISTORY_DIGEST`
to restore a previously active, compatible, non-deprecated version.
Use `release deprecate` with the same arguments to retire a version.
Retiring the active version leaves no implicit fallback. Active jobs
retain their approved plans. When [moving a project](WRITERS.md),
install matching code and release policy on its destination. Project
journals travel with the project. The operator's local release ledger
stays on the original home.
