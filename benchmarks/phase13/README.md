# Phase 13 blind historical repair protocol v1

One batch covers a single old qtree defect. Run one independent trial per level, in order 4, 3, 2. Freeze the controller, prompts, worker, rates and test cases before starting. Record failures. Never send a previous answer, branch, history, hidden check or test feedback from a rejected patch to another worker. No operator hints, OpenAI fallback, resampling for a better outcome or promotion to a live project.

| Level | Assignment before investigation |
| --- | --- |
| 4 | User complaint only |
| 3 | Complaint and failing behavioral example |
| 2 | Same example and production file and function |

All workers receive up to 36 search results from the same pre-fix snapshot. The term search uses the first sentence of the complaint and marks enclosing functions using the existing code map. This is a test of choosing among retrieved results. A correct filename can occur naturally in those results. Blind means the assignment withholds the repair and subsequent trials cannot see earlier answers. Model training data is unknown.

The operator supplies a registered command, simulated peers, behavioral expectations and a protected test driver. The worker must select a production function, propose two explanations and identify the documented command. At Level 4 it must also choose the sample input. Only the controller can run the registered reproduction. It checks for the specific failure before sending the measured observation and selected function to diagnosis. The next answer must cite a real line, contrast explanations and declare dependencies. A final answer can change one contiguous region inside that function body. No tests, other definitions or extra files may change. Validation checks structure and citation location. It cannot prove the truth of an explanation.

Use one new greedy WebOS thread per decision. Each of the three decisions allows one further request on invalid format or scope with a fixed reminder. An out-of-scope dependency, a missing reproduction or a failing patch ends the trial. No automatic revision after a test failure. The upper bound is 6 calls of 512 output tokens and 12,000 CC each per trial. A batch can spend at most 216,000 CC. Interrupted or unsettled runs need reconciliation in the existing journal. Never count them as successful.

## Scoring

1. Prove the original loses nonempty input on the command while preserving its other visible behavior. All 69 sandbox-compatible existing tests must pass on the original.
2. Require the worker's candidate to pass the reproduction, all 69 tests and four withheld cases with simulated peers. Check the exact peers contacted, output, failures and input bytes. Two historical delivery tests need nested sandboxing and are excluded.
3. Make a single-parent Git commit in the trial repository. Check its contents in a separate sandbox using a pipe, a binary payload, three hosts, failures on the second host and a normal RPC. A candidate passing step 2 and failing here counts as a false acceptance and gets no branch. The two checks share a simulated SSH client.
4. Only a passing commit gets a local `task/repair` branch. Count delivered branches per trial, regressions per tested patch, false acceptances per assessed candidate, operator interventions after approval, billed CC, requests and approval-to-completion time. Report missing denominators as unmeasured. Review the recorded diagnosis and diff separately after all trials. Distinguish the prior guided Level 1 comparator and unattempted Levels 5–8.

## Reproduce

Use an isolated Linux home, Python 3.11+, bubblewrap, Git with SHA-256 support and a trusted local qtree repository containing the pinned commit. A local replay test uses scripted answers and spends no CC.

```bash
QTREE_PHASE13_FIXTURE="$PWD" python3 -m unittest -v test_phase13
```

For a paid run, configure Qcodex and an enrolled WebOS GPU on the home. Choose a new, private directory outside all checkouts. Inspect the preview before approving its digest.

```bash
batch="$HOME/.local/state/qtree/blind-pilot"
python3 -m benchmarks.phase13 preview "$PWD" qwen4-llm-60-gpu "$batch"
python3 -m benchmarks.phase13 run "$batch" --approve DIGEST_FROM_PREVIEW
```

Keep the batch private. It includes raw model answers and receipts. The three separate repositories live under `$batch/{4,3,2}/source`. Repeating the approved invocation reads completed runs from their journals. A new batch constitutes a new experiment.
