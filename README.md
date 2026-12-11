# Canon

Canon is one page of rules, one card form and a few scripts for getting real work out of AI coding agents from more than one vendor. Every job starts from the owner's own dated words, is built by one model, and is checked by a different vendor's model before anyone calls it done. Everything said, decided, built and reviewed is kept as plain files, so any result can be traced back to the instruction it rests on.

It grew out of one person's daily work with Claude, Codex and Gemini side by side since July 2026. That working record now holds more than fifteen thousand typed messages. This repository is the method only: the rules, the tools, one made-up example, and the history of how the method was arrived at. The record itself stays private.

It is a method with working scripts, not an app to install. You read it, copy the rules page and the tools into your own project, and run your own AI tools through it. It works with Claude, Codex and Gemini.

A **card** is the one word to know. It is a one-page work order for an AI: what was asked, who builds it, who checks it, which files may be touched, and how each result is proved.

This page describes everything in the repository. The other pages hold the detail.

## The loop

1. **Outcome.** The owner says what they want, in their own words, in any vendor's chat.
2. **Card.** The agent writes one short card: the owner's dated words in quotes, the builder and the reviewer by model name, the exact files the builder may change, and numbered outcomes that each say how they will be proved.
3. **Check.** A script refuses a badly formed card before any worker starts, and prints how to fix it.
4. **Build.** One model builds in its own Git worktree, on its own branch, touching only the files the card lists.
5. **Review by a different vendor's model.** It gets the card and the result, read only, and tries each outcome before it reads the builder's own account.
6. **Repair.** A failed outcome goes back to the builder with the failing case, then is rechecked. The owner is not asked again.
7. **Record.** The card, the receipts, every review and every repair stay as files beside the card. The owner is told what is still open first, then what was proved.

The owner gives one Go per job. The rest runs without them.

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

## What is in this repository

Each part, in the order a job meets it.

### 1. The rules page

[AGENTS.md](AGENTS.md) is one page, about thirty lines. Claude, Codex and Gemini all read the same page; `CLAUDE.md` and `GEMINI.md` only point to it, so there is one set of rules and no copies to drift apart. It says who decides (the owner), that nothing is published without the owner's word, that a job gets one Go, that the reviewer is a different model from the builder, how work is split when several workers run side by side, and that open and failed items are reported before anything that passed.

### 2. The work card

[docs/CARDS.md](docs/CARDS.md) is the one form every job uses. A card states:

- the owner's dated words, in quotes, so the job rests on what was said and not on a model's memory of it;
- the builder and the reviewer, each by model name;
- the work branch and the exact commit the work starts from;
- the files the builder owns and the files it may not touch;
- numbered outcomes, each tagged with how it is proved: by reading the code, by a test, by a test through the real screen component, or by one walk of the running app.

The same page lists every refusal the tools can make and the fix for each.

### 3. The card checker

[tools/card_check.py](tools/card_check.py) reads a card and refuses a badly formed one. It runs three times on every job: before a worker is started, again at launch, and again when the worker ends. At the end it compares what the worker did against the card: the branch, the files changed, and any item left unfinished. Every refusal prints a `FIX:` line, so a refused card is repaired in one pass. A card that passes gets a fingerprint, so a later change to the card is visible.

### 4. The worker rules and the model guide

[docs/WORKER-RULES.md](docs/WORKER-RULES.md) holds the standing rules every worker reads before its card, so a card carries only its own job. [docs/choosing-models.md](docs/choosing-models.md) says how a builder and a reviewer are picked and why the reviewer is always a different model.

### 5. The launchers

[launchers/](launchers/) holds three PowerShell scripts, one each for Claude Code, Codex and Antigravity. Each starts one headless worker on one card. Before starting it runs the card check and refuses a model the card does not name, a wrong branch and a checkout with uncommitted changes. When the worker ends it runs the return check, which catches a worker that changed a file it did not own. It writes a receipt beside the card either way.

### 6. The review

There is no review script. The review is a second model from a different vendor, started read only by the same launcher, given the card and the delivered work. It tries each numbered outcome and a plausible failure case before it reads the builder's own account, and returns a verdict per outcome with the failing case for any that failed. That file is saved beside the card. [example/job/REVIEW-1.json](example/job/REVIEW-1.json) is one that failed an outcome, and [example/job/REVIEW-2.json](example/job/REVIEW-2.json) is the recheck that passed.

### 7. The completion checker

[tools/check_task.py](tools/check_task.py) and the `tools/check_task_*.py` files beside it answer one question: does every numbered outcome on the card have review evidence that is current for the delivered work? It names each outcome that does not. A job is not reported as done while it names any.

### 8. The journal

[docs/JOURNAL.md](docs/JOURNAL.md) explains it in full. In short: the chat tools already keep every message on disk. Four scripts pull the owner's messages out word for word, give each an id, set aside the ones a script sent, and build a journal with one page per project and one per month. None of the scripts calls a model.

A model is used for one thing only: it reads each message once and writes a one-line label (project, kind, a short gist). A fifth script, `words_todo.py`, lists only the messages that have no label yet, so keeping the journal current costs in proportion to the new messages and never the whole record. The owner's words are always copied, never rewritten, so nothing has to be regenerated when a model changes.

What it buys is a chain: this code came from this card, the card quotes these words, and the words are a numbered message typed on a known date. Rulings that matter become short numbered decision files that quote the dated words and carry dated amendments when the owner changes course.

### 9. The tests

[tools/tests/](tools/tests/) holds the tests for the card checker, the completion checker and the journaling scripts. They run with one command and need only `pytest` and Git.

### 10. The worked example

[example/](example/) is one made-up job, a page where a marina's dock crew logs arriving boats, followed from the first chat message to the passing recheck in twelve steps. It includes the chat, the pulled messages, the labels, the journal, a numbered decision with an amendment, a card that was refused, the refusal, the corrected card, the builder's return, a failed review, the repair and the passing recheck. [example/README.md](example/README.md) walks through it.

## How the method was arrived at

The tool is the easy part. The card is the hard part, because a card is only as good as its author's grasp of how software should be put together. So the learning is part of the system. [docs/DESIGN-HISTORY.md](docs/DESIGN-HISTORY.md) records it as eight dated decisions:

| Date | Decision |
|---|---|
| August 13, 2026 | Learn the language from the product's own code. Twelve Python lessons followed. |
| August 14, 2026 | Map the core of a computer science degree onto the product's code. |
| November 1, 2026 | Check every card with a program before any worker starts. The first card checker. |
| November 4, 2026 | Store every share as an exact fraction. |
| December 1, 2026 | Run a post-mortem on the whole year and score the cards that had been run. |
| December 4 to 5, 2026 | One rules page and one card form. |
| December 8, 2026 | Parts are proved by tests. The running app is walked once, on the joined result. |
| December 10, 2026 | Every refusal says how to fix it. |

The post-mortem produced a course of study called Architect Academy: 12 modules, 231 labs that each start from a failing test, about 2,200 annotated walkthroughs of real source files, and 25 case studies. The course reads the product's real source, so it is kept with that code and is not in this repository.

### How Canon and the course feed each other

The two are linked in both directions.

**Canon fed the course.** Canon keeps every card, review and repair as files. The post-mortem read that record back to the first commit. The failures became the 25 case studies, and the record of card runs became a scoreboard of how each model did on real jobs.

**The course fed the cards.** The post-mortem ended in a written list of card improvements. On December 4 to 5 the card form in this repository was built from the earlier way of writing cards plus that list. Each thing a card must state is something its author has to understand first:

| A card must state | What that takes | Where it was learned |
|---|---|---|
| Which files a worker owns and which it may not touch | Knowing where the seams are | Module 04: clean seams and contracts |
| What "done" means, with a proof for each outcome | Knowing what a test can show and what only a person at the screen can show | Module 07: verification |
| How the job splits across workers running side by side | Knowing what collides | Module 05: concurrency |
| What goes to the model and what stays in code | The model proposes and tested code decides | Modules 00 and 09 |
| Which model builds and which one reviews | Knowing how the models work and how they do on real jobs | Modules 08 and 10, and the scoreboard |
| Nothing that makes it fail before work starts | Knowing how cards have failed before | The post-mortem and the scoreboard |

**And it keeps going.** When a job goes badly, the mistake becomes a new check in the card checker, so the same card cannot be written again. The December 8 and December 10 decisions above are two of those.

## See it run

Check a card:

```
python tools/card_check.py example/job/CARD.md
```

It prints `PASS` and the card's fingerprint. Run it on `example/job/CARD-refused.md` to see four refusals, each with a `FIX:` line.

Run the tests:

```
python -m pytest tools/tests -q
```

Rebuild the example journal from its made-up chat, with no model:

```
python tools/rebuild_journal.py --root example/words
```

The first and third need only Python 3.12 or newer. The tests also need `pytest` and Git. Nothing else is installed.

## Use it on your own project

1. **Copy it in.** Put `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `docs/`, `tools/` and `launchers/` in a folder of your own. Each vendor's tool reads its own file on start: Codex reads `AGENTS.md`, Claude Code reads `CLAUDE.md`, and Gemini reads `GEMINI.md`. The last two only point to the first, so all three follow the same rules.
2. **Say what you want.** In any of the three chats, in your own words. The rules page tells the agent to write a card from it, in the form in `docs/CARDS.md`, and to show you the plan and wait for one Go.
3. **Check the card.**
   ```
   python tools/card_check.py <your card>
   ```
4. **Start the builder.** Use the launcher for the vendor the card names as builder. For Codex:
   ```
   pwsh -NoProfile -File launchers/fire-codex-job.ps1 -Card <your card> -Cwd <the work folder> -Model <the card's builder>
   ```
   `fire-claude-job.ps1` does the same for Claude Code, and `fire-agy-job.ps1` for Gemini through Antigravity.
5. **Start the reviewer.** The same command on a different vendor's launcher, with the card's reviewer as `-Model` and `-ReadOnly` added. It cannot change a file.
6. **Check it is finished.**
   ```
   python tools/check_task.py <your card> <the review file> --repo <the work folder>
   ```

Add `-DryRun` to any launcher to run its checks without starting a worker.

What you need: Git and Python 3.12 or newer for the checkers. For the launchers, PowerShell 7 on Windows, and each vendor's command-line tool installed and signed in on your own account: Claude Code, Codex, or Antigravity for Gemini. The Gemini launcher also wants a small settings file per run, kept in a `tools/carbon` folder you create; pass `-SettingsFile` with `-NewSettings` and it writes one from the card.

You can also use only part of it. The rules page and the card checker are useful on their own, with the agent started by hand.

## Why it is built this way

- **The person stays the authority.** A card without the owner's dated words is refused. No tool here approves work on the owner's behalf.
- **No model marks its own homework.** The reviewer is always a different model, in a fresh read-only session. The card checker refuses a card whose reviewer is the builder. The standing practice is to pick the reviewer from a different vendor, because models from different vendors fail in different ways.
- **Rules that a script can enforce are enforced by a script.** A model is not trusted to remember them.
- **The owner's words are never rewritten.** Where they are shown they are copied. The one thing a model adds is a short gist beside each entry in the day index, marked as a gist.
- **It is cheap to keep.** No model is spent on record keeping beyond one read of each new message.

## What it cannot do

- The card checker proves a card is well formed. It cannot tell whether the quote is what the owner typed or whether the outcomes cover what was asked. A person or the working chat reads the card against the message, and the reviewer checks the result.
- The launchers are PowerShell 7 on Windows and expect each vendor's command-line tool to be installed and signed in. The checkers, the journaling scripts and the tests are plain Python and run anywhere.
- This is a working copy with some of its history showing. The card checker still reads two older card forms so old cards stay checkable, and a few rules name a specific model because that is how the rule was written.

## What is not in this copy

- The record itself: the owner's real messages, decisions, cards and reviews.
- The course of study described above.
- A release check tied to one product. The launchers still ask for it on a release card and refuse to start when it is missing.
- The settings folder the Antigravity launcher expects under `tools/carbon`. That launcher needs it for a real run.
- Tests for the three launchers. They start real command-line tools and were left out.

## Names used here

"The owner" is the person the work is for. Sol and Astra are OpenAI models, Opus and Fable are Anthropic models, and Carbon and Neon are Google models. Antigravity is Google's agent tool, and "agy" is its command.

[MAP.md](MAP.md) is a one-page index of the files.
