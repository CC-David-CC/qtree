# Workflow qualification · December 12, 2026

The workflow engine is opt-in. The tests below used synthetic questions
and disposable projects. Private journals, host credentials, payment IDs
and raw transcripts are excluded from this repository.

The release passed 117 qtree tests independently on all four app-server
hosts. The WebOS inference suite passed 61 tests and the app-server-play
suite passed 106. Two free control workflows ran through an enrolled
project home. Their recorded nodes covered all 40 operations in the
schema, including pause, manual approval and cancellation.

## Same 100 questions, two schedules

Each request copied a different two-digit string from 00 through 99 with
a five-token output limit and its own app-server-independent WebOS thread,
turn and idempotency key. Every output had to equal its own input. The
join also had to reproduce the full ordered array. The final definition
SHA-256 was `ec703c0b196393cfb85b8bcd32b6deef264f8b7b03d3327c9568937870b23752`.
Only placement and concurrency changed. Each request had a 200 CC ceiling.

| Live run | GPU groups and completed requests | Correct | Elapsed | Charged | Outstanding |
|---|---|---:|---:|---:|---:|
| One slot | llm-60 × 100 | 100/100 | 107.493 s | 11,200 CC | 0 |
| Three slots | llm-60 × 42, llm-49 × 48, r730 × 10 | 100/100 | 43.499 s | 8,520 CC | 0 |

The run journal showed one attempt per question, 100 distinct threads per
run and no overlapping attempts in the serial case. The billing host
separately checked the 200 unique executions, signed counters, matching
ledger postings and released holds. Timing starts after discovery and
approval. Prices and cache state affect totals. This is a scheduling test
using short strings. It cannot predict a long-context speedup or model quality.

## Failure and integration exercises

| Exercise | Observed result |
|---|---|
| Offline overlap barrier | 4,096 independent calls, 2,048 simultaneously inside the simulated adapter, correct order, 3.758 s, 0 CC. This measures coroutine and journal capacity |
| Controller exit after a paid answer | Terminated the executing process before local settlement. Recovered the original receipt, finished a second question and delivered a duplicate receipt. Two signed orders, 144 CC, zero outstanding |
| API ceiling | 1 CC refused before worker grant, no charge. 200 CC allowed a 112 CC answer. The first deployment rejected both inputs, leading to an API parsing fix and regression test |
| Live mixed workflow | Concurrency changed from 1 to 3. Quorum, all, many, eligible and weighted selection, first-valid race, conflict resolution, snapshot and human approval. A real invalid answer triggered rephrasing with the same exact check. Final answer 17. All 21 signed orders matched 903 CC |
| Shared PCC preparation | Restarted the project coordinator while both CPU readers were submitted. Original job IDs survived. Two independent readers, seven signed model executions, two posted transfers, 20,613 CC. Verified PEAR and 17 at the two pinned source lines |
| Full receiver cache | One GPU preparation cost 529 CC. A changed-region copy was declined at the 8 GiB pool bound. No transfer charge. Reconciled the failed parent. Enabled tracked import eviction on the affected receiver and added preflight |
| Serial CPU reuse | A fresh 180 CC changed-region transfer succeeded after reclaiming a cold import. Readers ran sequentially. The first citation response was empty. The original run remained explicitly unverified. The stricter template now rejects missing citations after one disclosed correction |
| Reopen prepared copy | Restored 2,505 shared tokens on each reader, once from RAM and once from disk. Processed just 32 and 31 new question tokens. No new transfer or preparation. Verified both pinned quotes after the correction. Eight signed executions, 22,314 CC total including planning, review and citation work |
| Code delivery | Three isolated changes arrived through box-git. The combined commit passed four tests and additional checks for ranges, duplicate detection and the guide. Nine signed executions and two transfers matched 31,618 CC. The test project's main branch stayed unchanged |
| Project relocation | Paused an approval, froze the source, transferred the archive and Git bundle, verified the manifest digest, activated another host and continued the same run with its original input |
| Client continuity | Two Surface 16 clients and one Surface 13 returned equal statuses from the same project home. A Qcodex terminal showed the preview, approval, progress, final ordered result and the same result after reopening |
| Direct Qcodex adapter | A fresh read-only app-server thread returned the expected synthetic word and a 4,482 CC receipt |

### Placement incident

During early service testing the raw discovery list bypassed a Qcodex
exclusion. Eight synthetic digit calls ran on an excluded group, costing
184 CC. No project, source or chat data was included. Those runs are
excluded from the passing qualification results. Discovery now intersects
the filtered Qcodex registry and each home's `inference_hosts` allowlist.
It checks the selected group and its price again before dispatch.
A regression test injects an excluded host and an unregistered host.
All four installed homes listed exactly the three intended GPU groups
before the successful rerun.

## Reproduce

Run the free suite from the repository. Use a new private test directory.
The overlap exercise needs enough memory and disk for its journal.

```bash
python3 -m unittest -q
python3 -m qtree_flow.scale "$HOME/.local/state/qtree-test/overlap"
qtree flow simulate --template digits
qtree flow plan --template fleet-check
```

The following commands spend real CC with the local Qcodex credential.
Check group eligibility and run the preview without `--live` first.
Replace the example GPU groups with approved workers at the test site.

```bash
scratch=$(mktemp -d)
python3 -m qtree_flow.qualify "$scratch/runs" --workers qwen4-llm-60-gpu --limit 1 --live
python3 -m qtree_flow.qualify "$scratch/runs" --workers qwen4-llm-60-gpu qwen4-llm-49-gpu qwen4-r730-gpu --limit 3 --live
python3 -m qtree_flow.faults "$scratch/exit" --workers qwen4-llm-49-gpu --live
```

For a qualification journal use `qtree_flow.audit.audit(journal, rid)`.
Pass `usage=qtree_flow.webos.launcher().turn_usage` to compare independent
requests with the authenticated API. Server-side signature and ledger
verification requires the billing operator's private controls. Keep signing
credentials there.

For the free operator check, preview and approve `control-check` on a
registered home. When it pauses, send `continue` with JSON value `true`
and then `accept` with JSON value `true` at the second gate. Expect 17.
The separate `cancel-check` must finish cancelled before doing any work.
`test_team_workflows.OperatorCoverage` compares the union of executed
operations to the registered schema.

For a service run choose a synthetic project and request
`/fanout --flow fleet-check`. Inspect the groups, rates and total. While
it runs, change the limit with `qtree flow --project NAME limit wf-ID 1`,
then 3. Inspect the branch history before approving the review gate.
Use `qtree flow --project NAME audit wf-ID --live` to compare turn receipts.
The exact number of attempts depends on model responses and the race.

For the evidence test register a project with one approved batch, one
quantity and a superseded value in separate text files. Ask for just the
approved facts with `/fanout --workflow --gpu-prepare --checks 2 --on HOST QUESTION`.
Repeat with `--serial` after `--workflow` and `--from run-ID` before the
question. Check pin, prefix, restored token counts, new tokens and citations
in both parent records. For code, use the disposable writer setup in
[WRITERS.md](WRITERS.md). Verify all returned commit parents, allowed paths,
integrated tests and unchanged main before approving publication.

## Boundaries

* The 2,048-way concurrency test is simulated. Live testing used three GPU
  groups and a smaller CPU pool. Scheduling is coordinated per project home.
  There is no multi-home consensus database or global fair queue.
* The live restart tests interrupted the coordinator and application worker.
  Storage exhaustion, malformed state, delayed work, reassignment, registration
  changes and API failure also have local fault tests. The tests did not
  physically disconnect disks or power-cycle inference hardware.
* Model quality varies. A paid response can fail validation. Repetition,
  extra preparation and a revision can all add expense. Never infer correctness
  from the number of matching workers.
* WebOS covers direct CC metering. Team workflows use the existing rate-only
  approval. OpenAI account billing is external. Its adapter contract was
  tested with a substitute response. No live OpenAI spending is claimed.
* Live client and server runs cover the main compositions. The regression
  suite exercises individual operators, including negative paths. Run the
  same suite on every host before changing the default.
