# Project workflow pilot

[How to use the workflows](CODE_WORKFLOWS.md) · [Non-identifying counters](benchmarks/phase12.json)

These results cover one deployment and deliberately small examples.
The four jobs remain explicit applications of the v1 engine. No production
recipe was promoted. The project home was naked-builder. All real edits
and project tests ran there. Three Surfaces provided the controls.
Eligible inference hosts were llm-49, llm-60 and r730. No project branch
was pushed or merged during acceptance.

## What passed

* **Repair.** Number Lab began with four failing tests. Three workers
  independently fixed the generator, duplicate predicate and guide on
  the GPUs of r730, llm-49 and llm-60. All three failing assertions were
  reproduced separately. The integrated branch passed all four tests.
* **Feature.** The controller paused before implementation. The operator
  confirmed the default sequence, positive start, negative start and
  zero-length cases. The resulting branch includes four independent
  examples and a separate usage guide. All eight tests passed. The
  original one-line guide test was unchanged.
* **Historical repair.** A shallow isolated checkout contained only the
  pre-fix revision at `c99c3dc`. The home registered a mocked health check
  with a required stdin value. No real remote probe ran. The worker saw
  the affected function, line and intended solution, with no later Git
  history or fixed diff. Its
  one-line fix disconnected the subprocess stdin. The registered suite
  ran 70 tests in bubblewrap. Two legacy delivery tests themselves require
  bubblewrap, which the host disallows inside a second sandbox. After
  checking the parent, changed paths, exact one-line insertion and frozen
  fixture byte for byte, the operator ran the whole suite in a separate
  disposable checkout with an empty home. All 72 passed. This additional
  check was specific to the pilot. The general application never executes
  unreviewed writer code outside the test sandbox.
* **Research and review.** Serial GPU, serial CPU, mixed and multiple GPU
  jobs produced exact citations. A citation only establishes the source
  line. In an early review Qwen predicted failing tests even though the
  branch passed. A follow-up review ran all eight tests and flagged a
  predicted failure as unreproduced. The wording check is a heuristic.
  No model interpretation is promoted to a verified fact by matching a
  line or by worker agreement.
* **Interfaces.** All four installations passed Qcodex navigation, history,
  source, coverage and result checks. The native terminal showed the
  four jobs and the eight-test result. A Chromium check opened the private
  viewer, searched, followed a link, zoomed, toggled coverage, inspected
  diff and history, and confirmed rejection of an unauthenticated read.
  All four preview/cancel paths completed without worker dispatch.
* **Language support.** Six small fixtures each required a definition,
  a compiler or language-server confirmed call to that definition, and an
  observed line in the passing instrumented program. The larger home
  qtree sample had 42 approved files, 697 symbols and 11,463 candidate
  edges. Pyright reached its lookup limit. Some relationships therefore
  remain inferred or unresolved. Hidden files and three files matching
  credential screening were omitted from that sample.
* **Codex.** The installed OpenAI CLI at 0.166.0 rejected the configured
  6.3 Astra model. With the same sign-in, version 0.177.3 completed the
  6.3 Astra connectivity check at max effort. The Qcodex clients remained
  at their common 0.174.0 build. The separate rescue approval, rejection,
  exact payload and recheck path were exercised using controlled writers.
  Neither live repair required sending project code to OpenAI.

## Costs and reuse

| Run | Charged calls | CC | Result |
|---|---:|---:|---|
| Three GPU repairs | 3 | 1,307 | Four tests passed |
| Feature from the repaired commit | 2 | 1,973 | Eight tests passed |
| Historical replay | 1 | 1,696 | 70 registered checks passed |
| Serial GPU research | 4 | 12,030 | Three checked citations |
| Initial review | 7 | 21,945 | Four checked citations, incorrect predictions |
| Feature review | 5 | 21,313 | Four checked citations, eight tests passed |
| Initial mixed research | 2 | 5,808 | Two citations, one unresolved role, three zero-cost refusals |
| Mixed research after bounding CPU suffixes | 3 | 2,603 | Three citations, two distinct CPU readers |
| Serial CPU, instruction parent | 3 | 291 | Three citations |
| Serial CPU, source parent | 3 | 248 | Three citations |
| Three instruction parents | 3 | 256 | 59 tokens each |
| One source parent | 1 | 796 | 391 tokens |
| **Total** | **37** | **70,266** | **Zero outstanding CC** |

All 37 charged requests matched signed WebOS receipts, ledger charges and
released holds. The three checkpoint mismatches settled at zero. The
initial mixed run exceeded the ordinary reader suffix allowance. Limiting
the CPU packet to 780 bytes made room for its 128-token answer. The
mixed rerun restored 59 tokens per CPU from disk. Each CPU had a local
GPU parent. This pilot involved no cross-host checkpoint transfer.

On llm-60, the source parent included the generator, checker, tests and
guide. Three CPU replies restored 391 tokens apiece, once from disk and
twice from RAM. Total new input evaluated fell from 544 to 307 tokens.
Outputs differed in length too. The two three-question runs cost **423 CC**
with generic preparation and **1,044 CC** with source preparation, including
the respective 132 and 796 CC GPU calls. The source save reduced reader
work and cost more overall in this small example. Keep preparation
explicit. These runs do not establish a general break-even point.

## Reproduce and audit

Run `python3 -m unittest -q`. The final home build passed 156 tests.
Each Surface passed 155 with one language-toolchain test skipped.
`test_code.py` covers the synthetic project, retry and query limits,
invalid citations, declined and stale approvals, missing infrastructure,
independent expected outputs, failed integration, migration, index
invalidation, branch isolation and language fixtures. The older orchestration
and harness suites run unchanged.

Use the [project setup](CODE_WORKFLOWS.md) for a fresh synthetic run.
For the historical case, generate the profile with
`python3 /path/to/examples/code/replay-health.py` in a separate checkout of
the pinned pre-fix commit. Save its output outside the checkout. Register
that isolated repository under its own project and register the generated
profile on the home. Keep the ordinary qtree project untouched.

For each run, save private `qtree code --project NAME inspect RUN` output
and use `audit RUN --live` for turn reconciliation. Offline replay of
all ten project runs spent zero additional CC. The four setup runs
are accounted for separately. The aggregate exporter
`python3 benchmarks/phase12.py PRIVATE_DIRECTORY` reads one `.trace` file
per sample name in the public JSON. It checks turn uniqueness and workflow
totals. The independent signed-ledger check used the private accounting
host. Public artifacts omit personal paths, project run identifiers,
credentials, raw prompts, private traces and network addresses.
