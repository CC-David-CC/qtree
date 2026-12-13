# Phase 15 · Planning a feature within an approved scope

**Two features reached tested local branches with one approval per run.**
The same requests also passed with one GPU running the work serially.
Number Lab passed with its original request. The paired request needed
a clearer example of an invalid test count. Both proposals remain
isolated for review.

A person registered the projects, candidate files, observable outcomes,
test commands and spending limits. The live prompts gave the planners
the request, behavior contracts and a ranked source catalog. They had
no assignment list, expected file answers, reference edits or test code.
The controller validated the nominated files, compiled dependencies,
scheduled work, ran fixed checks and created local branches.

## Selected results

| Request | Schedule | Existing | Assignment | Joint | Total | CC |
|---|---|---:|---:|---:|---:|---:|
| Reverse output | Fleet | 16 | 7 | 2 | 25 | 19,424 |
| Reverse output | One GPU | 16 | 7 | 2 | 25 | 26,296 |
| Complete test counts, explicit exclusion | Fleet | 71 | 5 | 1 | 77 | 21,240 |
| Complete test counts, explicit exclusion | One GPU | 71 | 5 | 1 | 77 | 17,203 |

The selected fleet runs cost **40,664 CC** together. The single-GPU
counterparts cost **43,499 CC**. Scheduling changed between these runs.
Cache residency, overlapping activity and worker rates also varied.
These measurements do not establish a speed or price advantage.

**Number Lab** selected the generator, CLI and Markdown guide from five
files. The generator preceded the CLI, then the guide followed both.
The joint checks exercised twelve combinations and checked that the CLI
called the library. Separate review ran eleven doctest examples, sixty
additional reverse-order cases and three documented commands on each
selected commit.

**qtree and Qcodex** selected the evidence producer and the result
formatter from nine files in two repositories. The Qcodex result used
the controller's total and showed the assignment subtotal. The paired
trial exercised real Python helper subprocesses in a sandbox with the
external jobs list stubbed. A separate test used actual saved results.

| Reopened result | Existing compact total | Assignment subtotal | Proposed compact total |
|---|---:|---:|---:|
| Phase 14 paired build | 62 | 10 | 72 |
| Phase 15 paired build | 72 | 5 | 77 |

Each joint result had one branch label and two commit IDs. Substituting
the original controller or the original client separately broke the
joint acceptance check in each of the three successful paired trials.
The installed display still uses the existing counting rule.

## Full live trial record

The two call counts are planning and writing. Planning includes requests
for further excerpts. The outcome column identifies the gate that stopped
an unsuccessful run. Each row had a separate approval and run ID.

| Level | Planner | Request | Schedule | Calls | CC | Seconds | Outcome |
|---|---:|---|---|---:|---:|---:|---|
| 5 | 1 | Original | Fleet | 1 + 3 | 17,773 | 44.831 | Guide dropped a protected signature |
| 6 | 1 | Original | Fleet | 2 + 2 | 9,911 | 29.880 | Looked for assignments on the wrong object |
| 5 | 2 | Original | Fleet | 1 + 3 | 19,424 | 45.377 | Verified |
| 6 | 2 | Original | Fleet | 2 + 2 | 7,176 | 29.471 | Counted negative values |
| 5 | 2 | Original | One GPU | 1 + 3 | 26,296 | 13.433 | Verified |
| 6 | 2 | Original | One GPU | 4 + 2 | 18,724 | 11.820 | Counted negative values |
| 6 | 2 | Numeric example | Fleet | 2 + 0 | 6,065 | 4.468 | Neither proposal matched the schema |
| 6 | 2 | Numeric example | One GPU | 3 + 2 | 20,098 | 16.318 | Verified |
| 6 | 2 | Explicit exclusion | Fleet | 4 + 2 | 21,240 | 17.608 | Verified |
| 6 | 2 | Explicit exclusion | One GPU | 4 + 2 | 17,203 | 17.699 | Verified |

- Five of ten runs delivered verified results. All five unsuccessful
  runs stopped without a review branch. No run needed another decision
  after approval. We changed the controller or request between trials.
- Nine runs sealed plans. All 21 selected file assignments in those
  plans matched the held-out file targets. One trial never reached
  selection, so across all trials 21 of 23 expected files were selected.
  Six individual planning replies were invalid. One eligible proposal
  could proceed if the other failed validation, including in both selected
  paired runs. Agreement between two planners was not required.
- The 24 planning calls cost 60,694 CC. The 21 writing calls cost
  103,216 CC. All **45 calls and 163,910 CC** matched settled WebOS
  charges and signed receipts. No outstanding reservations remained.
  Offline replay spent zero CC.
- Fleet runs could use the GPU groups on llm-60, llm-49 and r730.
  The selected paired fleet run used the first two groups. Serial
  trials used only llm-60. Worktrees, sandboxes and journals stayed
  on the project home. The review UI was exercised from three Surfaces.
- Planner 1 passed a planner's suggested implementation to writers.
  One suggestion contradicted the data contract. Planner 2 retains the
  suggestion for inspection, uses the registered behavior directly and
  asks documentation writers to keep old signatures and examples.
  The test profiles and starting commits stayed fixed. The final paired
  request explicitly excluded negative and Boolean counts in all
  categories. These small, evolving trials measure this workflow on
  two registered features. They give no general success rate for open
  software projects.

## Recheck and reproduce

See [setup and controls](CODE_WORKFLOWS.md#let-qtree-plan-a-feature),
[the single-project contract](benchmarks/phase15/numbers.py),
[the paired contracts and brief variants](benchmarks/phase15/projects.py),
[the independent scorer](benchmarks/phase15/verify.py) and
[the aggregate data](benchmarks/phase15/results.json).

The release passed all 212 tests on the project home. Each of three
Surfaces passed 211 and skipped the multilingual analysis test that
requires the home toolchain. The Surface rerun used a temporary copy
of a single historical commit for five regression cases. We also
exercised the Qcodex project, jobs, results, history and Git change
views through its launcher interface.

The ordinary offline tests use disposable Git repositories, local Python
workers and the normal controller and sandbox. They cover missing grants,
stale previews, invalid proposals, exhausted reads, a shared budget,
blocked delivery, explicit example confirmation, plan disagreement and
recovery from an interruption between two branch updates.

```bash
python3 -m unittest -q test_automatic test_assembly
```

On the original project home, the verification command uses a run ID.
It compares the recorded plan with held-out targets, checks revision,
parent, tree, changed paths and registered test digests, and reruns
the final checks in fresh sandboxes. A failed workflow gets a check for
unintended delivery. The JSON output includes call counts, CC, elapsed
time, precision, recall, missed prerequisites and human decisions.

```bash
python3 -m benchmarks.phase15.verify RUN_ID
```

To repeat the lab setup, use clean standalone local copies with the
names and pinned main revisions in the profiles. Set a local Git author
and leave remotes empty. Registration refuses conflicting profiles.
The Number Lab base and reference responses are local artifacts. The
controller can run the public offline tests without them.

```bash
python3 -m benchmarks.phase15 register 5 "$LAB_ROOT"
python3 -m benchmarks.phase15 register 6 "$LAB_ROOT"
python3 -m benchmarks.phase15 scripted 5 "$PRIVATE_REPLIES" --serial
```

Scripted mode is an operator action. It can create local branches and
has no WebOS dispatch. Its private JSON file has a `changes` array
with `file`, `covers`, `goal` and optional `after`, and a `files` map
of writer answers keyed by alias and relative path. In this fixture
only, `file` and `after` use alias-prefixed paths converted to catalog IDs
at runtime. Each answer contains `content` or an `edits` list. Four
journaled scripted runs and their serial controls produced matching Git
trees at zero CC. Private prompts, run IDs, receipts, candidate changes,
branches and local filesystem paths stay outside the published data.
