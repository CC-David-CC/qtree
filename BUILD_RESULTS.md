# Phase 14 · Assigned builds across files and repositories

**One approval delivered a local review branch for Number Lab and, in
a separate run, a matched pair of local qtree and Qcodex branches.**
The paired feature passed both with a single GPU doing all four
assignments serially and with three GPU groups sharing the work.

A person selected files, dependency edges, test commands, examples and
worker instructions. qtree owned dispatch, retries, acceptance, cost
accounting, integration and recovery. Automatic decomposition remains
open. No OpenAI fallback, CPU prefill, checkpoint copy, merge, push or
installation of the proposed features was part of these runs.

## After review

Both selected results were approved and reverified. The signed increment,
CLI and guide now have a separate local main in Number Lab. The original
repair exercises remain intact. The selected project link and verification
card shipped in qtree and Qcodex. The compact line counted 62 tests on
the paired result. Its ten assignment checks were visible only in the full
report. The [automatic planning pilot](PLANNING_RESULTS.md) uses these
promoted versions as starting points and tests a more complete count.

## What the two selected live results prove

| Trial | Existing tests | Assignment tests | Joint tests | Total | CC | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| Number Lab, final fleet run | 8 | 8 | 2 | 18 | 10,715 | 31.235 |
| qtree + Qcodex, final fleet run | 61 | 10 | 1 | 72 | 15,515 | 37.275 |

Each total counts the final suite once. Earlier baseline and isolated
checks repeat some tests. A separate process read the delivered Git
objects and ran the final tests again. All 90 checks passed again.

**Number Lab** added a signed increment, a JSON command line and a
guide. The library assignment gates the CLI and documentation. The
integration tests exercised twelve combinations of count and step and
verified that the CLI really calls the library. Review of an earlier
branch found that its guide overstated the empty case. The selected
branch explains that a zero step always raises an error, even with zero
count. Eight additional docstring examples and direct library and CLI
checks for that edge case passed.

**qtree and Qcodex** added a link from `/jobs` to the latest project
workflow with its status and cost, and a compact evidence line in
`/result`. The server summary and client formatting assignments can
run independently. The server handler needs the summary. The client
adapter waits for the formatter and handler. The two repositories use
different Git object formats. Each member has its own parent, tree and
commit ID. They share a run ID and review branch name.

The paired sandbox exercised the Python controller and Qcodex helper,
with isolated project state and a stubbed external worker list. It checked
that existing options survived, selected the new action and verified
the result across the actual helper subprocess boundary. Replacing just
the controller or just the client with its original revision lost the
link in both negative controls. A further check fed the selected pair
its combined evidence through an isolated journal. The compact line showed
62 tests (61 existing and one joint), while the full report also recorded
ten assignment tests and both Git commit IDs. The shared branch name
appeared once. The final client catches only `RuntimeError` on the
optional lookup. The branch still inherits the existing controller timeout.

These trials cover the Python interface. They used the existing native
launcher on the Surfaces for the workflow controls. They did not rebuild
the Rust application or install the candidate UI. A separate installed
file-reader smoke test passed on a Surface. That binary-dependent test
is outside the 30 Qcodex Python regression tests in the sandbox.

## Infrastructure controls

| Scripted run | Worker slots | Replies | Seconds | CC | Branches |
|---|---:|---:|---:|---:|---:|
| Number Lab serial | 1 | 3 | 1.881 | 0 | 1 |
| Number Lab concurrent | 2 | 3 | 2.157 | 0 | 1 |
| Paired serial | 1 | 4 | 7.391 | 0 | 2 |
| Paired concurrent | 2 | 4 | 7.896 | 0 | 2 |

The serial controls used fresh copies. The concurrent controls used
the isolated project homes. Both schedules produced identical Git trees
in every repository. A local answer file supplied these replies. No
scripted patch entered a live run. The controls predate the later
reply-parser and diagnostic refinements.

Separate [controller tests](test_assembly.py) cover broken baselines,
rejected prerequisites, out-of-scope proposals, stale members, conflicting
refs, exhausted budgets and incompatible changes. One test interrupts
delivery after the first ref exists. Resumption installs the missing
ref without calling either writer again. Another moves a ref after
completion and confirms that fresh verification refuses it.

## All live attempts

| Level | Brief and scheduling | Adapter | Calls | CC | Seconds | Outcome |
|---|---|---:|---:|---:|---:|---|
| 5 | Initial fleet | 1 | 4 | 10,473 | 35.048 | Wrong CLI import |
| 5 | Layout, fleet | 1 | 3 | 7,776 | 29.956 | Verified |
| 5 | Layout, fleet serial | 1 | 3 | 8,305 | 35.473 | Verified |
| 5 | Layout, one GPU | 1 | 3 | 13,538 | 9.789 | Verified |
| 5 | Initial brief, fleet | 3 | 3 | 8,701 | 36.728 | Verified, guide issue found in review |
| 5 | Review notes, fleet | 3 | 3 | 10,715 | 31.235 | Selected |
| 6 | Initial fleet | 1 | 4 | 11,265 | 30.715 | Incorrect suite and view types |
| 6 | Types, fleet | 1 | 4 | 14,286 | 32.979 | Controller rejected prefaced JSON |
| 6 | Types, one GPU | 2 | 4 | 19,516 | 12.590 | Missing function-local import |
| 6 | Types, fleet | 2 | 5 | 17,996 | 35.920 | Client routing failed |
| 6 | Integration points, one GPU | 3 | 4 | 21,004 | 18.459 | Verified, broad exception handler |
| 6 | Integration points, fleet | 3 | 4 | 12,858 | 34.546 | Verified, broad exception handler |
| 6 | Review notes, fleet | 3 | 4 | 15,515 | 37.275 | Selected |

Across 13 approved live runs, **48 generation calls cost 171,948 CC**.
All 48 matched settled, signed WebOS receipts and the ledger. No credits
remained reserved. Offline replay added zero CC. Five runs stopped
before delivery. None of the failed runs left a review branch. No
intervention occurred inside a run. Operators amended instructions or
the controller between runs. Unapproved previews are excluded.

Time is measured from approval to the terminal journal event. Runs
overlapped and shared machines. Counts include retries. The fleet used
the eligible GPU groups on llm-60, llm-49 and r730. One-GPU runs used
llm-60. These small, evolving trials do not estimate comparative speed
or success on arbitrary requests. The two selected runs together cost
26,230 CC.

The registered files, dependency graph, checks and bases stayed fixed.
Adapter 2 clarified repository labels and allowed one final JSON object
after a short prose preamble. Adapter 3 added restricted diagnostic
feedback. Both selected runs passed on their first proposals. These
runs cannot establish a causal benefit from diagnostic feedback.
Manual review still found issues outside the original checks.
A verified branch requires review before release.

## Recheck or repeat

The [workflow guide](CODE_WORKFLOWS.md#build-an-assigned-feature-across-files-or-repositories)
covers registration, scope and delivery. The profiles and exact brief
variants are in [numbers.py](benchmarks/phase14/numbers.py) and
[projects.py](benchmarks/phase14/projects.py).

The lab launcher expects independent Git copies with the fixed project
names, exact base IDs, clean `main` checkouts, local author identity and
no remotes. It refuses to replace another project's registration. The
original Number Lab pilot commit and the reference replies are local
artifacts. Public CI can run the self-contained temporary-repository
tests without these copies or any live credentials.

```bash
python3 -m unittest -q test_assembly
python3 -m benchmarks.phase14 register 5 "$LAB_ROOT"
python3 -m benchmarks.phase14 register 6 "$LAB_ROOT"
python3 -m benchmarks.phase14 scripted 6 "$PRIVATE_REPLIES" --serial
python3 -m benchmarks.phase14.verify RUN_ID
```

On the project home, `scripted` is an explicit operator action that
runs the graph and can create local review branches. Its JSON file maps
each assignment ID to one reply with `content` or an `edits` list of
unique `old` and `new` replacements. The live service cannot dispatch
this private backend. Use a separate preview through Qcodex for live work.
Private journals, answer files, run IDs, credentials, candidate diffs
and branch tips are excluded from this report.
