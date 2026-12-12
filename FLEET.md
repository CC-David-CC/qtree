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

Administration stays outside chat. A compatible new worker should appear
through authenticated discovery without a new client build. Python programs
should be able to use those same fleet operations directly.

## Available with Qcodex 0.174.8

1. Finish a GPU answer. Use `/cache` for its thread ID.
2. For a local side question, try `/btw --cpu What was the project code?`.
3. For a remote CPU, request a free quote with
   `qcodex copy THREAD_UUID --to r730`. On an enabled account, review the
   price and run the printed confirmation command if you want the copy.
4. Open `qtree --root THREAD_UUID --cpu r730` and select the latest GPU
   turn. **Shift+P** offers optional preparation. **c** asks the question.

Transfer costs 1 CC per MiB rounded up once after verified delivery.
An available matching copy costs zero to copy again. Preparation and
answers have separate charges. Warming moves work earlier. A saved
answer can outlive its temporary checkpoint.

## Native Qcodex roadmap

- Discover compatible machines from WebOS. Offer a picker and shortcuts.
- Use `/workers`, `/worker`, `/transfer`, `/prepare` and
  `/btw --cpu --on r730 QUESTION` from the current chat. Preserve clipboard
  `/copy` and existing local commands.
- Use `/tree` for navigation and comparisons. A GPU switch applies to the
  chat and can reread history. A CPU continuation opens a saved read-only
  branch for short text questions. Return to the GPU for tools or images.
- Confirm each paid copy and optional warm-up. Sending a question buys
  normal metered inference. Preserve the selected turn during submitted
  work even when its parent advances.
- Use `/jobs` to recover submitted steps after disconnects. Wait for a new
  choice before starting another paid step. Protect needed checkpoint
  generations temporarily within existing disk budgets.
- Test on the active hosts and three Surfaces before rollout. Leave offline
  machines out of service. Keep recurring storage charges and experimental
  split decoding off.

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
