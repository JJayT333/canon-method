# Map

One page. What each piece is, and how they connect.

## The pieces

| Piece | What it is |
|---|---|
| `AGENTS.md` | The rules page. Every agent on every vendor reads this same page. `CLAUDE.md` and `GEMINI.md` only point to it. |
| `docs/DESIGN-HISTORY.md` | Eight dated decision records: why the cards look the way they do, and the course of study they came out of. |
| `docs/CARDS.md` | The one card form, the three checks (before a worker starts, at launch, and when it ends), and a table of every refusal the tools make with how to fix each. |
| `docs/WORKER-RULES.md` | The standing rules every worker reads before its card, so a card carries only its own job. |
| `docs/choosing-models.md` | How a builder and a reviewer are picked, and why the reviewer is always a different model. |
| `docs/JOURNAL.md` | How the owner's words become a searchable journal and numbered decisions. |
| `tools/card_check.py` | The card checker. Run before a worker starts, at launch, and when the worker ends. |
| `tools/check_task.py` and `tools/check_task_*.py` | The completion checker. Counts which numbered outcomes have current review evidence and names the ones that do not. |
| `tools/pull_words.py`, `words_chunks.py`, `words_origin.py`, `words_journal.py` | The four journaling scripts, in the order they run. None calls a model. `rebuild_journal.py` runs the second and fourth together. `words_todo.py` lists only the messages that still need a label. |
| `tools/tests/` | The tests for the two checkers and for the journaling scripts. |
| `launchers/fire-claude-job.ps1`, `fire-codex-job.ps1`, `fire-agy-job.ps1` | Start one headless worker on one card, on Claude Code, Codex or Antigravity. Each runs the card check first and the return check last, and writes a receipt beside the card. |
| `example/` | One made-up job from first message to passing recheck. Start at `example/README.md`. |

## How they connect

```
 the owner's words                      (typed into any vendor's tool)
        |
        |  pull, chunks, origin         scripts, no model
        v
 plain files of messages  --- label --->  journal by project and by day
        |                (a model, once)          |
        |                                         v
        |                                 numbered decisions
        v                                         |
   WORK CARD  <------ quotes the dated words -----+
        |
        |  card_check.py                refuses a badly formed card, with a fix line
        v
   BUILDER      (one vendor's model, in its own worktree, only the owned files)
        |
        |  card_check.py --finish       wrong files, wrong branch, unfinished items
        v
   REVIEWER     (a different vendor's model, read only, tries each outcome first)
        |
        +--- an outcome fails ---> back to the BUILDER with the failing case, then recheck
        |
        v
   check_task.py                        every numbered outcome has current evidence, or it is named as open
        |
        v
   THE RECORD   (card, receipts, reviews, repairs: plain files beside the card)
```

## What is not in this copy

- The record itself. The working record holds the owner's real messages, decisions, cards and reviews, and stays private.
- The landed gate, a release check tied to one product. The launchers still ask for it on a release card and refuse to start when it is missing.
- The settings folder the Antigravity launcher expects under `tools/carbon`. That launcher needs it for a real run.
- Tests for the three launchers. They start real command-line tools and were left out.

## What you need to run it

- Python 3.12 or newer, `pytest` and Git for the checkers, the journaling scripts and the tests. Nothing else is imported.
- PowerShell 7 on Windows for the launchers, with the vendor's command-line tool installed and signed in: Claude Code, Codex or Antigravity.
