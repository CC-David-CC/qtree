# Phase 13 · From a complaint to a tested branch

The Surface submitted an ordinary **Fix bug** request to the project home.
The first proposed fix failed. A different worker received the measured
failure, tried a different change, and returned a branch that passed all
70 registered tests. The operator did not have to pick the file, line,
command or solution after submitting the complaint.

This example starts from a **project with a registered regression check**.
A person had already translated the complaint into expected behavior.
The experiment does not establish that the system can discover arbitrary
bugs, write its own trustworthy tests or finish a whole project.

[Use the workflow](CODE_WORKFLOWS.md#try-a-complaint-in-health-lab) ·
[Blind protocol](benchmarks/phase13/README.md) ·
[Scorecard data](benchmarks/phase13.json)

## The request

> When I run the fleet health check, subsequent terminal input sometimes
> disappears. Investigate and fix it without changing existing behavior.

A disposable project on naked-builder used the pre-fix qtree commit
`c99c3dc`. The fixture simulated SSH clients that read available input.
The old command lost all 21 queued bytes. The repaired command preserved
all 21, still contacted the right peers and still reported failed checks.
A second set of checks varied the peer names, failure position and input
device. All 768 binary bytes remained in the pipe, and a separate
request that needed its input still received it. No real peer was probed.

## Eight-level scorecard

| Level and assignment | Delivered | Seconds | CC | Human signals | Regression failures | False accepts |
|---|---:|---:|---:|---:|---:|---:|
| 1 · Given line and solution, prior guided run | 1/1 | 3.042 | 1,696 | 0 | 0/1 | — |
| 2 · Given function and failing example | 1/1 | 9.574 | 10,598 | 0 | 0/1 | 0/1 |
| 3 · Given failing example | 1/1 | 9.687 | 10,064 | 0 | 0/1 | 0/1 |
| 4 · Complaint alone | 0/1 | 5.852 | 4,802 | 0 | — | — |
| 5 · Assigned multi-file build | [5/6](BUILD_RESULTS.md) | 178.229 | 59,508 | 0 | 0/5 | — |
| 6 · Assigned multi-repository build | [3/7](BUILD_RESULTS.md) | 202.484 | 112,440 | 0 | 0/3 | — |
| 7 · Complete a WebOS business workflow | Untested | — | — | — | — | — |
| 8 · Discover, prioritize and repair across WebOS | Untested | — | — | — | — | — |

Levels 1–4 each represent a single attempt on the same historical defect.
Levels 5–6 sum all live attempts at two different features, including
failures and follow-ups with revised instructions. Several runs overlapped.
The registered regressions passed on every delivered build. These levels
have no independent false-accept rate. Review found documentation and
exception-handling issues in earlier passing branches. The selected
follow-ups addressed them. See the [complete build scorecard](BUILD_RESULTS.md).
A dash means no measurement. Time runs from approval to the terminal
journal event. Human signals count decisions required during execution.
An operator defined the fixture and scope before approval and reviewed
the resulting diffs afterward. There were no mid-run hints. Regression
failures count candidate suites that broke a previously passing baseline.
False accepts count candidates that passed the primary tests but failed
the separate assessment. Neither rate estimates reliability on other bugs.

* **Level 1** used the [prior profile](examples/code/replay-health.py)
  and an explicit solution. Its 70 registered tests included a check on
  the implementation. It predates the separate assessment.
* **Levels 4, 3 and 2** ran in that order using the frozen protocol at
  `16455cc`, independent shallow Git repositories and fresh greedy WebOS
  threads on llm-60. No previous answers, later commits, stored history or
  hidden test source went into the requests. Search results included real
  file and function names from 42 approved files.
* **Level 4** initially identified the right file and function. It proposed
  `python team_access.py health`. A separate check confirmed that the
  sandbox lacked `python`. Substituting `python3` also bypassed the shell
  wrapper that configures the simulated peer. The retry named a different
  file and an undocumented command. The controller stopped before a patch.
  Locating a relevant file is useful partial progress. Delivery requires
  a tested branch.
* **Levels 3 and 2** independently selected the same repair. They left
  output capture and error handling intact and disconnected only the
  health subprocess's standard input. Each passed 69 existing sandbox
  tests, a reproduction, four withheld cases and four separate controls.
  The two trees were identical. After verifying the exact one-line diff,
  a separate disposable checkout of that tree passed all 71 historical
  tests, including two tests that require their own sandbox.
* **Levels 5 and 6** demonstrate coordination of operator-defined assignments.
  Independent decomposition of an arbitrary feature remains open.

## What changed in the running application

The blind pilot asked a model to spell a command the home already knew.
The application now owns reproduction. It checks the original first,
selects up to six functions from the approved map, validates the worker's
selection and source line, then tests the proposed change in isolation.
A plan is a hypothesis. Only passing checks can produce a branch.

| Separate Qcodex service run | Result | Seconds | Calls | CC |
|---|---|---:|---:|---:|
| Original retry reused the rejected plan | No branch, both edits failed | 5.742 | 3 | 5,816 |
| Independent retry with measured test feedback | Verified branch, 70 tests passed | 9.695 | 3 | 3,058 |

Both used the same complaint and a fresh project with the same pre-fix
base. The second run followed a controller change between runs. Neither
run replaces the blind Level 4 result. In the successful run llm-60
identified the correct function but incorrectly blamed output capture.
The first edit failed. The controller gave llm-49 the original source,
the failed-check counts and the alternative hypothesis. Its edit added
one line, `stdin=subprocess.DEVNULL,`. The controller included the
registered regression test and preserved the original checkout.
The initial diagnosis remains visible as a hypothesis.

The second run reused 1,655 tokens from host RAM. Its lower CC cost
cannot be attributed to the retry change alone. All 14 requests across
the blind pilot (25,464 CC) and both application runs (8,874 CC) matched
signed WebOS receipts, ledger entries and released holds. No OpenAI
request, automatic merge or project push occurred. The earlier guided
comparator is excluded from the **34,338 CC** total.

For comparison, the [Phase 12 reviews](CODE_RESULTS.md) consumed 43,258 of
70,266 CC (61.6%). Four second attempts accounted for 10,594 CC. The new
repair path uses test outcomes for acceptance and reports the evidence
separately from the model's explanation.

## Recheck the evidence

The home passed 170 tests with the optional historical Git fixture enabled.
Each Surface passed 164 tests with six optional tests skipped. Qcodex's
fleet interface on each Surface opened the job, rejection, tested branch
and both file changes. Replaying the two recorded service jobs added zero CC.

Use the [protocol instructions](benchmarks/phase13/README.md) for a fresh
batch. To export a scorecard from private records, run
`python3 -m benchmarks.score_phase13 BATCH --prior GUIDED_TRACE` from the
repository root. Omit the prior trace if unavailable. The export omits
prompts, source text, private paths, account details and run identifiers.
