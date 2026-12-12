# How the fleet works

When you choose a machine, you choose where the model does its math.
Your project directory and the conversation stay with their app server.
A fork shares the history through one selected turn. Git worktrees give
separate tasks independent files. A checkpoint is a temporary shortcut
for the model. Losing one can make a later answer slower or more
expensive. It does not erase your chat.

| Part | What it owns |
|---|---|
| Qcodex | Chat, side questions, worker selection, confirmations and receipts |
| Codex app server | Conversations, forks, permissions and the workspace |
| qtree | Exploring branches, comparing answers, worktrees and Surface assignments |
| WebOS inference | Available workers, account permissions, prices, jobs and receipts |
| PCC | Checking, saving, copying and reopening model state |
| Operator tools | Adding hardware, changing rates and maintaining services |

Administration stays outside chat. Qcodex discovers the enabled groups
through WebOS. Operators add a compatible group and tariff to the backend.
Python programs can call the same API directly.

## Try it in Qcodex 0.176.1

For multi-machine investigations and project work, see [Project teams](TEAMS.md).

1. After a GPU answer, open `/workers`. Select a group to see rates and choices.
2. Ask `/btw --cpu --on r730 What was the batch code?`. When copying is
   necessary, review the size and price. You can stop after the copy,
   request a separate warm-up quote or send the question. If the save
   is already available, the question starts normal metered inference.
3. Open `/jobs` in the original chat to recover the answer and charge.
   You can request cancellation for active inference. Completed work can
   still cost CC. Reopening a receipt never sends a second question.
4. Open `/tree` to select a completed turn, read a branch, compare
   answers or draft a new question. A GPU can fork from an earlier turn.
   A CPU needs a current compatible save. Choosing a GPU for an older
   turn can cost a full reread.

`/transfer r730` quotes a copy. Delivery costs 1 CC per MiB rounded up once.
`/prepare r730` quotes the separate cost of getting saved CPU branches
ready. `/prepare --btw` warms a different instruction set for local
`/btw --cpu`. Neither type of warm-up is required. `/worker llm-60 gpu`
offers to change future main replies for the current chat. GPU-to-GPU
checkpoint import is outside this workflow.

The current groups cover llm-49, llm-60 and r730 with CPU and GPU
choices, plus monitor-middle with GPU only. Use live discovery for the
current list. Check [Qcodex controls](https://github.com/CC-David-CC/codex/blob/qcodex/worker-placement/qcodex/README.md)
and the [WebOS API](https://github.com/CC-David-CC/WebOS/blob/webos/chat-cache/scripts/webos_inference/fleet.md)
for commands, job limits and deployment details. [qtree shortcuts](USAGE.md)
also cover worktrees and moving a task to another Surface.

## Six live checks on December 12, 2026

Each source GPU read a synthetic conversation. We copied that checkpoint
to the other two hosts and asked their CPUs for a code from the original.
All six answers matched. These are individual observations for saved CPU
branches. Times start after copy delivery. The first question includes
the CPU's new branch instructions. CC in the last column covers the answer
and its input, with transfer priced separately.

| Source GPU | Answering CPU | Reused tokens | New input | Seconds | Answer CC |
|---|---|---:|---:|---:|---:|
| llm-49 | llm-60 | 30,279 | 1,021 | 204.4 | 1,778 |
| llm-49 | r730 | 30,279 | 1,021 | 624.5 | 2,840 |
| llm-60 | llm-49 | 15,360 | 1,015 | 172.6 | 1,438 |
| llm-60 | r730 | 15,360 | 1,015 | 590.5 | 1,646 |
| r730 | llm-49 | 8,510 | 1,015 | 167.7 | 954 |
| r730 | llm-60 | 8,510 | 1,015 | 182.2 | 683 |

The two r730 readers ran concurrently. With the 15,360-token parent
already warm, r730 reused 16,364 tokens, read 11 new ones and answered
in 23.3 seconds for 670 CC. With the 30,279-token parent, llm-60 reused
31,283 tokens, read 17 new ones and answered in 9.2 seconds for 795 CC.
A warm repeat on llm-60 from the smaller r730 parent took 4.9 seconds
for 244 CC. Warming can move much of the wait earlier. It also has its
own price and the worker can evict the result.

## Where your chat and the model's work live

| Location | What is saved |
|---|---|
| Surface or app-server host | The local thread, its turns, fork history, workspace and files |
| WebOS PostgreSQL | API requests and responses while retained, job and turn IDs, worker placement, copy receipts, checksums and CC accounting |
| Worker disk | PCC checkpoint files, including the model's KV state |
| Worker RAM or GPU memory | State currently loaded for quick reuse |

PostgreSQL can tell WebOS where a checkpoint was delivered. The worker
checks that the file is still present and matches the receipt. A receipt
cannot recreate a missing checkpoint. If the last compatible copy is gone,
you can still read the original chat. Continuing on a GPU can cost fresh
input CC because it may have to read the history again. A CPU continuation
requires a compatible checkpoint.

For example, llm-60 can read a long document once and save its work to
disk. If you approve a copy to r730, the bytes travel through the WebOS
coordinator to that worker. PostgreSQL records the delivery and price.
A CPU on r730 can then reopen the saved work and answer a short question.
Neither a Git push nor copying the conversation text moves the KV state.

## What happens when the chat moves on

In a live test the saved turn contained the code LILAC. We reserved that
turn, changed the main chat's code to VIOLET, then started the CPU answer.
The CPU returned LILAC, reused 7,239 tokens from disk and evaluated 829
new tokens. The worker released its temporary protection afterward.

In a separate test we disconnected the requesting client during generation.
Looking up the job returned the expected answer and a 244 CC receipt.
Cancelling another preparation left a 697 CC charge for work already
performed. Check the final status before submitting another request.
