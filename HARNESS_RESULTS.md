# Harness qualification results

Measured on December 12, 2026. [Operating guide](HARNESS.md) ·
[Offline measurements](benchmarks/phase11.json) ·
[Qualified recipe and live evidence](examples/harness/qualified-addition.json)

**The controller ran without any model.** The same addition contract
also passed on CPU, GPU, mixed and multi-host WebOS workers. Only
`addition@1` reached the qualified channel. No production version was
activated. These are small, controlled tests of orchestration. They do
not establish general model accuracy or qualify arbitrary software edits.

## What changed when we changed the workflow

The arithmetic suite has 13 cases. Eight should return the right number.
The others should reject, pause or decline the input. Each comparison
starts from the same four simulated workers, seed, requests, fault
schedule and checks, with the named change applied separately.

| Trial | Expected outcomes | Simulated CC | Interpretation |
|---|---:|---:|---|
| Two rounds allowed, two matching answers | 13/13 | 68 | Reference policy |
| Limit concurrency to one | 13/13 | 68 | The same logical requests fit in a queue |
| Use just one GPU identity | 12/13 | 64 | A conflict has no fresh independent verifier |
| Use two identities, one CPU and one GPU | 12/13 | 64 | The first round already used both |
| Stop after one round | 7/13 | 36 | Six recoverable cases lost their retry |
| Accept one checked answer | 13/13 | 48 | This corpus cannot establish whether a weaker threshold is safe elsewhere |
| Ask three workers | 12/13 | 74 | An extra request changes which injected failures reach the threshold |
| Remove recovery rules in a candidate definition | 7/13 | 36 | The default release policy rejects this regression |

The simulated verbose worker deliberately returns malformed text for a
plain prompt. Under that fixed profile, precise formatting instructions
improved the score from 9/13 to 13/13. With reuse requested and one
worker missing the checkpoint, preferring a local checkpoint raised the
simulated hit rate from 70.27% to 72.97%. These are controlled examples of
prompt and placement sensitivity. Actual model, network and cache effects
require their own live trials. The controller did not change defaults.

## Offline methodology

Run the following from the repository root. The benchmark uses isolated
temporary journals. Use `qtree harness benchmark --directory DIR` to keep
a private set of journals under a fresh subdirectory of DIR.

```bash
python3 -m unittest -q
python3 -m benchmarks.phase11 > report.json
python3 -m qtree_harness.prove
qtree harness benchmark --split qualification
qtree harness compare '[{"rounds":1},{"concurrency":1},{"processors":["gpu"]}]'
```

The [development](examples/harness/development.json) and
[qualification](examples/harness/qualification.json) sets use distinct
inputs. The latter is held back from the experiment loop and is public
for reproducibility. Keep new release cases separate as the examples
become familiar. The two sets exercise the same fault families. Their
scores are correlated.

The fixtures include conversations, a generated long text with 4,900
or 5,200 preceding lines, a binary RGB image with a text task, a
one-file Git project, arithmetic, source contradictions, forged
quotations, wrong hashes, untrusted control-shaped JSON, a missing
answer, conflicting workers, stale capacity and billing ambiguity.
The simulator takes a seed and a per-stage, per-round, per-copy fault
map. Replies and delays depend on stable logical identities. The
answer key is held outside worker inputs. Only the trusted simulation
adapter sees the fault schedule.

[The offline driver](benchmarks/phase11.py) runs each split twice and
requires identical decision fingerprints. A fingerprint covers selection,
ordered worker assignments, gates, transitions and charges for settled
runs. Pending operations use a fingerprint of held attempts. Run IDs,
timestamps and completion order can vary. The controller replays the
journal independently of the original workers.

| Measure | Development | Qualification |
|---|---:|---:|
| Expected outcome and answer | 35/35 | 35/35 |
| Wrong acceptances | 0/12 | 0/12 |
| Rejected or missing valid answers | 0/23 | 0/23 |
| Verified answers with gate evidence | 23/23 | 23/23 |
| Terminal runs at observation | 23/35 | 23/35 |
| Successful recoveries | 7/7 | 7/7 |
| Cases using another round | 14/35 | 14/35 |
| Selection or review needed | 10/35 | 10/35 |
| Virtual CC settled / held | 144 / 2 | 144 / 2 |
| Run time across cases | 827 ms | 913 ms |
| Requested checkpoint reuse in base profile | 0% | 0% |
| Measured worker slot utilization | 1.55% | 1.74% |

Each split ended with 23 verified answers, eight rejections waiting for
acknowledgment, one unverified result, one uncertain charge, one invalid
input and one choice for a human. Leaving a questionable result paused
is an expected outcome. The uncertain case deliberately leaves **two
virtual CC** held. All actual live reservations settled.

Timing covers preview through the observed state and excludes the
subsequent audit replay. Utilization divides summed finished worker
duration by elapsed time times the smaller of approved concurrency
and available slots. Short Python tasks spend much of their time waiting
for durable writes. These figures do not measure processor load.
Checkpoint reuse counts hits per attempted request. Worker baselines
count dispatched, checked and passing answers separately.
The report records case-level outcomes, per-recipe summaries, worker
measurements, a model profile and one-factor comparisons with deltas.
Origins reflect injected failures or the first failing boundary.
A malformed reply alone cannot identify the real-world cause of an error.

A Linux subprocess also ran the same arithmetic recipe and replay under
a **256 MiB virtual address-space limit** and a **2 MiB per-file limit**.
It passed at about 31 MiB peak resident memory and 225,280 journal bytes.
Separate tests refused insufficient memory, disk, context, missing
checkpoints and insufficient distinct workers before dispatch. File
limits test a constrained process. They do not reproduce a full disk.

## Live evidence

The synthetic setup created one short GPU parent on each approved host.
The first five runs used 6 + 11. The recovery run used 9 + 22. Each
required two replies, the correct type, exact integer arithmetic and
agreement. Every run passed. Times include scheduling and settlement
after approval, with preparation accounted for separately.

| Live workers | Seconds | Actual CC | Reused tokens across two requests |
|---|---:|---:|---:|
| llm-49 CPU | 12.36 | 30 | 114 |
| llm-60 GPU | 2.23 | 136 | 34 |
| llm-60 and r730 CPUs | 18.13 | 33 | 114 |
| llm-49 and r730 GPUs | 4.66 | 99 | 0 |
| llm-60 CPU and llm-49 GPU | 5.18 | 35 | 91 |
| llm-49 GPU with controller interruption | 2.33 | 89 | 34 |

The three parents cost 248 CC. The six runs cost 422 CC. All 15 request
receipts in the 670 CC matrix matched WebOS accounting. An independent
operator check verified receipt signatures, counter values, ledger amounts
and released holds. Private credentials, actual receipts and journal
identifiers stay outside the repository. The public release record
contains aggregate measurements and fingerprints.

Each CPU request reused the GPU parent's 57 tokens and evaluated 28
new tokens. In the single-CPU trial the first request read the parent
from local disk and the second used host RAM. No LAN transfer was
purchased. This test says nothing about transfer costs at long context.

The crash test terminated a child process after a paid response and
before local settlement. The journal retained a 500 CC reservation.
The restarted controller reconciled the first attempt, completed the
second request and returned 31. There were two billable requests and
zero remaining reservations. Separate offline tests left missing
receipts unresolved and proved that resuming cannot redispatch an
uncertain effect.

On the four enrolled app-server hosts the same release files matched,
the coordinator and writer were active and all 140 tests passed on
each host. A native Qcodex preview showed a 0 CC cap and returned 25
for 7 + 18. The Qcodex bridge submitted 19 + 4 to the project home
with Python and then with two GPUs. Both returned 23. The two other
Surface clients read identical results. The live pair cost 168 CC.
The existing digits workflow also passed.

Two live matrix runs including setup, plus that additional GPU pair,
used **1,508 CC across 32 signed requests** in this phase. Replay cost
zero. No production routing or model defaults changed.

## Reproduce the paid matrix

Use an authorized private test account and a **fresh** output path.
Each named host must expose a compatible GPU group and a CPU reader.
The live command creates synthetic checkpoints, interrupts its own
child and reconciles the saved answer. The maximum approved envelope
is 19,500 CC, including the three parents. Actual costs depend on rates,
worker state and retries. Without `--paid`, the proof command runs only
the local resource-limited test.

```bash
python3 -m qtree_harness.prove --paid \
  --directory "$HOME/private-trials/first-matrix" \
  --hosts llm-49 llm-60 r730
```

The command writes the journal and a candidate qualification report
under the private directory. It stops at qualified. Production approval
and activation are separate [operator actions](HARNESS.md). If it
stops early, inspect the existing journal before considering any new
paid run. Do not publish the private directory.
