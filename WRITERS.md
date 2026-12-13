# Running a project from any Surface

For a selected project, new jobs use [supervised mode](DESK.md).
The examples here opt in to model-written team experiments with `--lab`.


Give the project one always-on home. It keeps the run ID, approvals and receipts. A writer can use a different physical machine for inference. The host that runs its app server owns its working files. The home and writers can run on the same or separate hosts.

## From Qcodex

1. Choose `/project number-lab`.
2. Use `/fanout --lab Which lines define the output?` for a report or `/fanout --lab --edit Fix duplicate detection and its documentation` for changes.
3. Check the home, revision, files, commands, eligible machines, exchange and rates. Approve once if they match. The home keeps running when this Surface sleeps.
4. On any linked Surface use `/result RUN_ID` or `/team` → **Team runs**. The home reports the combined SHA, files, checks and per-step CC. Review the branch before publishing.

`/fanout --lab --checks 4 --on r730 QUESTION` requests four independent checks. Order the options as `[--openai] [--edit] [--checks N] [--on HOST[,HOST]] [--from RUN_ID]`. A saved turn can be reused for read-only work. The CLI accepts `qtree fanout --project NAME --mode edit --checks 4 --cpu qwen4-r730-cpu 'REQUEST'`.

A project report can quote exact lines. The home looks up the selected lines in the pinned Git objects and records their location and hash. The verification covers the quoted text. The model can still miss a relevant line or misunderstand it. Missing, conflicting or unsupported material is marked unresolved. A successful edit reports the exact changes and the checks that passed. Read the diff before relying on the code. The controller never merges into main automatically.

## Enroll the machines

Use a single operator's trusted Linux hosts, already accessible through verified administrator SSH logins. Install qtree and Qcodex on each app host, sign in separately, check `qcodex doctor`, and install `qtree service install`. Configure the client aliases in the private fleet file or use the example. Install Git, Python 3.11+ and bubblewrap. Set linger for the service user where logout should leave work running.

From the operator console run the following once. Replace the aliases with the actual enrolled hosts. The optional relay is for bootstrap only.

```bash
qtree access enroll --git box-git --via surface13-8=surface16-2 \
    surface16-1 surface16-2 surface13-8 naked-builder
qtree access health
```

An SSH alias can differ from the hostname reported by Linux. Verify the
system name through the trusted administrator route and add
`--hostname worker=system-name` to enrollment, rotation and revocation.
Here `worker` is the alias used in the client list. qtree checks the system
name during discovery and again on the destination before making changes.
It records the mapping privately and keeps the alias in job and server
records. A changed hostname requires a fresh check from the administrator.

Run health on every participant. This command uses the private qtree configuration and pinned server keys. The shared Ed25519 key lives on the app hosts only. The Git server receives its public half. Each restricted entry permits recognized source addresses and a forced qtree protocol or a designated Git exchange. The key cannot start a login shell, forward ports or an agent. A host address change needs refreshed enrollment.

**Trust boundary.** All enrolled app hosts act as the same operator. A compromise of any one exposes the shared credential and the ability to request project actions, including approval. The sender address check helps route work. It does not provide a separate cryptographic identity per writer. Leave unrelated machines out of this list. Use the same arguments with `qtree access rotate` for a fresh key or `qtree access revoke` to remove managed entries. Keep existing administrator access. Rotation visits hosts one at a time, so stop new jobs until all health checks pass. Revoke removed machines before rotating the remaining set. Never put the private SSH directory, API keys, state databases or transfer packages in Git.

## Give box-git one project

Create a **new dedicated** bare exchange from a trusted Git bundle containing the approved main. The administrator owns main. Use an empty destination. Only enable a repository after the hook is in place.

```bash
umask 077
mkdir -p "$HOME/git/qtree"
cd "$HOME/git/qtree"
git clone --bare --branch main /private/path/number-lab.bundle number-lab.git
cd number-lab.git
git remote remove origin
git config receive.fsckObjects true
git config receive.maxInputSize 8388608
install -m 700 "$HOME/.config/qtree/ssh/gate.py" hooks/pre-receive
touch qtree-enabled
```

Use the same project name at the home. Each exchange must have a main matching the home commit. The hook accepts creation of a new `refs/heads/task/run-…/part-N` with one parent equal to main. It denies deletes, rewrites, merges, tags and changes to main. Remove the marker to disable access. Exchange users can read the repository history. Use a clean repository suitable for every enrolled writer. The registered path list limits what a model receives and a task can change. Tests see a disposable copy of the tracked project with no .git, network or home credentials. Keep tests outside the editable list.

## Register the work

On the home register the fixed inputs, writer pool and checks. Each part needs an independent test when another part is needed for the full suite. If a part has no specific test it runs the full suite.

```bash
qtree project add number-lab --repo "$HOME/Projects/number-lab" \
  --path maker.py --path checker.py --path guide.txt \
  --writer surface16-2 --writer surface13-8 --writer naked-builder --writer surface16-1 \
  --part-test 'maker.py=python3 -m unittest -q test_numbers.Tests.test_make' \
  --part-test 'checker.py=python3 -m unittest -q test_numbers.Tests.test_duplicates' \
  --part-test 'guide.txt=python3 -m unittest -q test_numbers.Tests.test_guide' \
  --test 'python3 -m unittest -q'
```

On each other participant link the project with `qtree project link number-lab naked-builder`. On every selected writer, including the home if selected, run the following.

```bash
qtree writer join number-lab
qtree writer install --slots 1
qtree writer status
```

Enrollment pins the home, revision, exchange, paths, writer list and checks. Rejoin after a change. Use `qtree writer leave NAME` to stop pulling new work. Additional slots let a host overlap checkouts, waits and isolated checks. Its paid local coordinator still processes assignments in order. Start with two on a machine with more cores, measure disk and memory use and increase if appropriate. WebOS inference slots are independent. qtree limits simultaneous saved branches per home to four and honors the approved and currently available reader slots. WebOS enforces its own account limits.

## Recovery and charging

The home gives each file a preferred writer for 18 seconds. Then any enrolled, approved writer may claim it. Heartbeats renew 90-second leases. An unstarted task can move on expiry. Once an app server starts a paid proposal, only its original host can reconcile the durable assignment. A missing or uncertain journal stops replay. If a host goes to sleep at that point, bring it back to finish settlement. After settlement, another writer can finish tests and delivery with the same proposal. It looks up the existing ref first. The home independently checks parent, changed file, file mode, exact replacement and test results before cherry-picking into an isolated integration branch. No task data, model state or account keys are passed through box-git.

An edit approval covers a fresh GPU proposal per registered file on the chosen writers, plus the listed review, copy and optional warm-up operations. No overall CC cap is applied. The home totals settled receipts from all participants. Costs already incurred survive cancellation. If a job is interrupted during payment, check the writer's run ID and account receipts before authorizing any repeat. Only an explicit CLI publish approval with a separately registered destination permits final publication. The private task exchange and the publication destination have separate permissions.

## Move to a bigger home

1. On the current home run `qtree project move-plan number-lab`. Finish active work, resolve paused requests and clean the checkout. Enroll the replacement host with the fleet, set up its service and sign in there. Keep the old host reachable.
2. Run `qtree project pack number-lab "$HOME/private-export"` on the old home. Use a new directory. This freezes approvals and cancels unapproved previews. Save the printed digest. Copy the private directory over a trusted operator connection. It contains Git branches, private questions, results, policies and receipts. It excludes SSH and API keys, running processes, app-server sessions and PCC files. Treat its contents as sensitive.
3. On the new host run `qtree project restore number-lab "$HOME/private-export" --repo "$HOME/Projects/number-lab" --digest DIGEST` with a new checkout path and the independently retained digest. Inspect the files, history, worktree commit and receipts before activation. Check local Git author settings. Register any changed writers and publication destination explicitly. The new home starts frozen. Old results are read-only. Start a fresh GPU turn for new work.
4. Run `qtree project activate number-lab` on the new home only. Relink the other clients and rejoin the writers. Keep the old home frozen. A link change clears cached routes for the previous home. Test one small request before retiring anything.
5. To roll back before new work, freeze the replacement with a new pack, activate the original and point clients back. If new work already exists, export it first and reconcile those revisions and receipts. Never run two active homes for the same project.

## A busy worker

The home grants GPU proposal slots inside the same database transaction
that records a writer starting. Other writers keep their leases while they
wait. If another project fills the GPU, a writer can retry once after an
HTTP 429 **only** when its original turn receipt confirms zero pending
requests, completions, CC, restored, evaluated and accepted tokens.
The journal retains that receipt. An ambiguous result stays paused.

For a paused run with an unconfirmed writer, check the original hosts.
Run `qtree reconcile RUN_ID` locally on the home to ask the same writers
to reconnect to their existing assignments. A missing original journal
cannot authorize a fresh paid attempt. The command keeps completed
proposals. It cannot reopen an archived or cancelled run.

## Acceptance checks

The December 12 synthetic exercises used one persistent home and three
Surfaces. A four-check report used three CPU groups and two parent deliveries.
Surface13 reopened the completed report from its ID and read the two exact
approved lines. One subsequent test reported missing citations. The source
selector now reads the pinned files independently of the earlier model
interpretation. A repeat recovered both quotations. Its readers each
restored 2,506 tokens from RAM and evaluated 32 and 34 new tokens.

Number Lab delivered three task commits from separate worktrees. The home
checked each change and ran four combined tests. The private main stayed at
its original commit. In the recovery exercise, duplicate approval produced
one run, two busy requests had zero usage, and another Surface tested and
posted a previously settled proposal. The combined result passed all four
tests. A separate move rehearsal restored a completed run, the combined
commit and the settled CC total in an isolated destination. No live project
was moved.
