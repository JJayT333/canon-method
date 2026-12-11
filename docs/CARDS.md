# How Canon writes and checks a card

One form, for Claude, Codex and Gemini. The same card is read before the worker starts (`tools\card_check.py`) and at completion (`tools\check_task.py`). The standing worker rules live once in `docs\WORKER-RULES.md` and are never copied onto a card.

## The card

```markdown
# Canon task: the arrival form saves the tie-up time and never overwrites a saved arrival

Scope: The arrival form, its save call and their tests in the Harbor Log app. Opus builds because the work is a screen and its save path; Sol reviews because the risk is in the save rule and Sol is a different vendor's model. The slip map and the sign-in page stay with their owners.
Builder: Opus
Reviewer: Sol
Deliver to: work/arrival-form
Base: 4f2a9c1d7e3b8a6f5c0d1e2f3a4b5c6d7e8f9a0b
Owned files: ["app/arrivals/form.py", "app/arrivals/save.py", "app/arrivals/tests/test_form.py", "app/arrivals/tests/test_save.py"]
Forbidden files: ["app/slips", "app/release"]
Sources: app/arrivals/form.py, and Decision 0001 with its amendment in the decisions folder beside this job.

Owner words (2026-09-14): "The time has to be the time the boat tied up, typed in by the crew, not the time somebody pressed save."
Owner words (2026-09-14): "Rule: an arrival is never edited or deleted once it is saved."
Owner words (2026-09-15): "For ten minutes after saving, the person who logged it can fix a typo in the boat name, and only the boat name."

## Done when
1. [test] The saved time is the tie-up time the crew typed, not the save time. Save an arrival typed as 14:05 at 15:10 and check the stored time is 14:05.
2. [test] A saved arrival cannot be deleted or overwritten, and no field but the boat name can ever be changed. Try a delete, a second save with the same id and a change to the slip, and check the stored entry is unchanged and each attempt is refused.
3. [test] For ten minutes the person who logged an arrival can change its boat name only. Change the name at minute 9, then try at minute 11, then try the slip at minute 1, and check only the first is accepted.
```

- **Owner words.** At least one line `Owner words (YYYY-MM-DD): "..."` with the exact words of the person the work is for. A card without them is refused. Copy them; never paraphrase inside the quotes.
- **Builder, Reviewer.** Model names only: Sol, Astra, Opus, Fable, Carbon, or a full model id. Several reviewers are separated by commas. There must be at least one, and each must be a different model from the builder. Put the reason for the choice in Scope.
- **Owned files.** The exact files the worker may change, as a JSON list with forward slashes. `[]` for a job that changes none, such as a read or a review; the worker must then leave a Git checkout exactly as it found it.
- **Every card** has `Scope:`, `Builder:`, `Reviewer:` and `Deliver to:`, each exactly once above `## Done when`, including a card with `Owned files: []`; there, `Deliver to:` names the record folder the result lands in.
- **A card that owns files** also needs `Base:` (the full starting commit), `Deliver to:` (the bare work branch, never main or a release branch) and `Forbidden files:` (a file or a folder; `[]` when there are none).
- **Sources.** One line, or a `## Sources` section: what the worker reads first.
- **Done when.** Exactly one `## Done when` heading. Under it, until the next heading, only numbered lines (`1. ...`), one outcome per line, each number once: no wrapped lines, notes or bullets. Each numbered outcome starts with how it is proved: `[read]`, `[test]`, `[mounted_fixture]` or `[app_walk]`. Then the outcome, then the command or action that would expose a failure. When the card is a slice of a longer list, keep the original numbers and say in Scope who owns the rest.
- **One walk per job.** `[app_walk]` goes only on the card for the one walk of the joined tip, or on a job that is a single card. A group or repair card proves what the owner sees on screen with `[test]` through the real component, never a stand-in, plus the other model's read-only review, and lists those screen items under `## For the join walk`. Canon copies them onto the join walk card. No group or repair is served and walked on its own, and a repair is never re-walked; the join walk covers it. Any other walk needs the owner's word. (Added 2026-12-08, after a day lost to a walk per group and per repair.)

## Before dispatch

Canon checks each card against these. Each one cost a repair round on 2026-12-08.

- The trace follows the click path from the screen the outcome names to the save call, and the card owns every file on that path, not only the obvious component.
- The outcome agrees with the design already in the code. Read the component before writing what it should do.
- Wiring through a shared entry file (a store, a router, an index) is named on the card and given to the joiner up front.
- The builder runs its own proofs, the type check, and the test files the card names for the modules that import a changed file. The card writer names those test files; the builder does not sweep for them. Never put `npx vitest related` on a card for a file that is imported widely: on 2026-12-10 it ran about 12,300 tests per slice, close to the whole suite, three times at once, and proved nothing the join's one suite run did not. The wide run happens once, at the join. A Claude builder gets a test command only when the launch passes it as one exact `-ExtraAllowed` command with the file names written out, and the card names those files; otherwise the card names an `npm run` script for it.
- A card with a `pytest` command names the Python that runs it, by full path. A bare `python` may lack the project's packages, so the test dies at its first command. Check that the named one still exists and still collects before writing it on a card.
- Before a card changes a rule or a string that tests lean on (a lock rule, a label, a list of allowed operations), search the whole product folder for it, tests included, and put every test file that asserts it on the owned list. A guessed list of folders misses them (2026-12-10: two stops in one job).
- A stop instruction on a card names the one outcome it covers. "If X cannot be done, stop" with no outcome named stops the whole card (2026-12-10).
- Every reviewer and walker gets its ports on the card. Nobody picks its own. A port the worker must not use is written with `never` or `do not` before the number in the same clause, such as `never port 5323`; any other mention of a port is checked as a port the card assigns, and fails if it is in use.
- Commit messages are dated.
- A small item added mid-job folds into an existing card that shares its files, never its own card, build and review.
- Any `C:\` or `J:\` path written on the card must exist, unless its line says `worker creates` (for example `Write C:\work\x\report.md; the worker creates it.`). `created` and `creates` without `worker` before it do not count, so an input path still has to exist. A `python.exe` path must exist even on such a line.
- No time limit (rule 11). No em-dashes.

## The three checks

```powershell
python tools/card_check.py <card>
```

Before anything starts. Reads the form from the card (`--form auto` is the default) and, for a readable card in an ordinary check, prints it on a `FORM:` line. Then prints `PASS` and the card's fingerprint, or one `FAIL` line per problem; a `FAIL` with a known fix is followed by a `FIX:` line saying how to write the card so it passes. Put the fingerprint in the dispatch. `python tools/check_task.py <card>` prints the same fingerprint.

```powershell
python tools/card_check.py <card> --form auto --start <checkout> --model=<model> --snapshot <file>
```

At launch. Refuses a model the card does not name as builder (as reviewer, with `--read-only`). For a build of a card that owns files (not a read-only launch) it also refuses a checkout that is on another branch, is not at Base, or is not clean. Each refusal prints its `FIX:` line; the launchers copy both lines into the run receipt.

```powershell
python tools/card_check.py <card> --form auto --finish <checkout> --snapshot <file> --last <the worker's final message>
```

When the worker ends. `OPEN:` lines name a changed file outside the owned list (any changed file at all, when the card owns none), a forbidden file, a branch switch during the run, owned work left uncommitted, a card edited after launch, and a return whose last lines are not `UNFINISHED_ITEMS: NONE`. The worker's own list of unfinished items is printed word for word. Exit 1 keeps the job open. `--verify <checkout>` runs the Git part by hand.

## Starting a worker

Use the launchers in `launchers\`: `fire-codex-job.ps1`, `fire-claude-job.ps1`, `fire-agy-job.ps1`, each with `-Card`, `-Cwd` and `-Model`, and `-ReadOnly` for a review. They run the launch check, tell the worker which model and role it is, run the finish check, and write the result to the run receipt beside the card. A failed check starts no worker. `-SkipCardCheck` starts no worker either; it is accepted only with `-DryRun`. A retry keeps the earlier attempt: the old receipt is appended to `CODEX-RUN-HISTORY.md`, `CLAUDE-RUN-HISTORY.md` or `AGY-RUN-HISTORY.md` beside it before the receipt is replaced.

Two habits:

- Dry run every card through its own launcher, with the same `-Card`, `-Cwd`, `-Model` and flags (for Carbon, the same `-SettingsFile`), before the real launch. After a Carbon dry run with `-NewSettings`, keep `-SettingsFile` and drop `-NewSettings` for the real launch: the file now exists, and `-NewSettings` never overwrites one. A dry run runs the card check, the launch check and the landed gate, and for Carbon the settings check, and starts no worker. It catches a wrong card path, a wrong Base, branch or model, a dirty checkout and a refused settings file before the real launch does.
- Edit a card by exact text, never by character position. A position edit lands a line in the wrong place, for example under `## Done when`.

For Carbon, `-NewSettings` with `-SettingsFile <new file under tools\carbon>` writes the run settings from the card: reads for the worktree, the card folder, the rule files and each named source that is one existing file under `record`; writes for `OUTPUT.md` and the role file beside the card and, for a builder, each owned file; denies for the settings file, and for the worktree on a review or a card that owns no files. It grants no commands; add exact commands by hand, then dry run again without `-NewSettings`. It never overwrites a file. The generated settings are checked before any file exists at the `-SettingsFile` path, so a rejected file is never written there; the kept file is checked again under the lock.

## What the gates refuse

Every rule a tool enforces before or during a launch. The first column is the row in the 2026-12-10 card refusal findings (`-` for a rule those findings did not list). A refused card or launch prints the `FAIL` or `Settings refused:` line and, where one is known, a `FIX:` line.

| # | Rule | Enforced by | How to write it so it passes |
|---|---|---|---|
| | **The card check** | | |
| 1 | Every `port N`, `ports N, N` or `ports N to N` on the card is probed, and a port that is listening fails the card. A mention is skipped only when `never`, `do not`, `don't` or `avoid` stands before the number in the same clause (a clause ends at a period or semicolon). Each mention is judged alone: `No worker may use port N` and `the demo holds port N; touch none` are probed. | `tools\card_check.py` `preflight` | For a fenced port write `never port N`. For an assigned port pick one that is free. |
| 2 | A `C:\` or `J:\` path that does not exist fails, unless its line holds `worker creates`, `create`, `you make`, `new worktree`, `made by` or `output file`, or sits under a `SAVE AS YOU GO` section on a card of any form. `created`, and `creates` without `worker` before it, do not count. The exemption covers every path on that line except a `python.exe` path, in any letter case, which must exist. | `tools\card_check.py` `preflight` | Correct the path, or say on the same line that the worker creates it. |
| 3 | A path ending `python.exe` must exist even on an exempt line. On a line that is not exempt, a wildcard path passes when anything matches it. | `tools\card_check.py` `preflight` | Give the real `python.exe` path. Make a pattern match something that exists. |
| 4 | The word `tesseract` anywhere on the card requires the Tesseract program on this PC. | `tools\card_check.py` `preflight` | Install it, or leave the word off a card that does not use it. |
| 5 | `Scope:`, `Builder:`, `Reviewer:` and `Deliver to:` each appear exactly once above `## Done when`, on every card, including one with `Owned files: []`. | `tools\check_task.py` `read_brief`, shown as `FAIL 6` | Write each once. With `Owned files: []`, `Deliver to:` names the record folder. |
| 6 | Under `## Done when`, until the next `#` or `##` heading, every non-blank line is `N. text`, each number once, at least one. A wrapped line, a note or a bullet fails. Each outcome starts with `[read]`, `[test]`, `[mounted_fixture]` or `[app_walk]`. | `tools\check_task.py` `read_brief`; `tools\card_check.py` | One outcome per numbered line. Notes go above `## Done when`. |
| 7 | Exactly one `## Done when` heading. | `tools\check_task.py` `read_brief` | One heading. |
| 8 | The checker reads the form from the card unless `--form` names one, and prints `FORM:` for a readable card in an ordinary check (not for an unreadable card or `--gate-request`). A card with `Builder:` and `## Done when` is the task form; `# CARD:` is the old Opus form; anything else is the old Codex form. | `tools\card_check.py` `main` | Run `python tools/card_check.py <card>`; check that `FORM: task` is printed for a new card. |
| 9 | `final check`, `shell\build.ps1`, `Setup-1.2.exe` or `/D=C:` anywhere on the card, even inside a prohibition, calls the landed gate: the card needs one `GATE TARGET: <branch> at <head>` line and the gate must pass. The Codex and Carbon launchers ask on every card. The Claude launcher asks when `-Cwd` is a product checkout, the card has a `GATE TARGET:` line, or an old-form card carries a mark. | `tools\card_check.py` `gate_request`; the three launchers | Leave those words off a card that is not a release or landing; say `the last review`, not `final check`. |
| 10 | `Coordinator: Astra` is refused. | `tools\card_check.py` | Name the coordinator the owner named, or leave the line out. |
| 11 | `Owned files:` and `Forbidden files:` are JSON lists of exact repository paths: forward slashes, no wildcard, no repeat, no `.git`. A card that owns files also needs `Base:` (40 characters), `Forbidden files:`, and `Deliver to:` with only a work branch name, never main, master or a release branch. | `tools\check_task_git.py` `paths`; `tools\card_check.py` | `["tools/x.py"]`; `Deliver to: work/topic-1210`. |
| 12 | The launch names `-Model`, and it is the card's builder (its reviewer with `-ReadOnly`). The Codex launcher has no default model. For a build of a card that owns files, the checkout is on `Deliver to`, at `Base`, and clean; a read-only launch skips these three. | `tools\card_check.py` `start_problems` | Pass `-Model`. Use the branch's existing worktree when there is one; otherwise cut one with `git worktree add -b <Deliver to> <folder> <Base>`. Commit or remove a stray file; never reset. Correct `Base:` only after confirming which commit was intended. |
| - | A `Owner words (YYYY-MM-DD): "..."` line and a `Sources:` line (or `## Sources`) above `## Done when`. | `tools\card_check.py` `task_fields` | Copy the exact words with the date; name what the worker reads first. |
| | **All three launchers** | | |
| 13 | A retry keeps the earlier attempt: the old receipt is appended under `## earlier attempt` to `<CODEX, CLAUDE or AGY>-RUN-HISTORY.md` beside it, and only then replaced. A receipt or history that is a folder, link or junction stops the launch. | `fire-codex-job.ps1`, `fire-claude-job.ps1`, `fire-agy-job.ps1` | Leave both as plain files in the card folder. |
| 14 | A card that changes while the check runs is refused. | the three launchers | Do not edit the card during a launch. |
| - | The card path must exist. `-SkipCardCheck` starts no worker; it is accepted only with `-DryRun`. | the three launchers | Dry run first; never skip the check on a real launch. |
| | **The Carbon launcher, `fire-agy-job.ps1`** | | |
| 15 | `-DryRun` runs the settings check when `-SettingsFile` is given, writes `- settings: <file> (SHA256 ...)` or `- settings refused: ...` with a `FIX:` line, and starts no engine. A dry run without `-SettingsFile` passes and writes `- settings: NOT CHECKED`. | `fire-agy-job.ps1` | Dry run with the same `-SettingsFile` as the real launch. |
| 16 | A real launch needs `-SettingsFile`, under `tools\carbon`, outside the worktree, the card folder and Temp. `-NewSettings` writes a new one there (never over a file) only after the generated settings pass the check, so a rejected file is never written. | `fire-agy-job.ps1` | Keep settings in `tools\carbon`, or use `-NewSettings` once, then launch with the same `-SettingsFile` and without `-NewSettings`. |
| 17 | Settings keys are fixed: `agentMode` `""`, `toolPermission` `request-review`, `allowNonWorkspaceAccess` `false`, and `permissions` with an `allow` list (`ask` and `deny` optional). | `Assert-RunSettings` | Use exactly those keys. |
| 18 | Read grants: only the worktree, the card's own folder, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `docs\WORKER-RULES.md`, and single existing files under `record` that the card names. | `Assert-RunSettings` | Name a record file on the card (row 19) or copy it into the card folder. |
| 19 | A record file counts as named only through a `Named source files: ["C:/..."]` JSON line, or as one bare full path at the very end of the `Sources:` line (or right before `. Then`). | `Get-NamedSources` | Prefer `Named source files:` with a JSON list. |
| 20 | Write grants: only `OUTPUT.md` and `DOC-LINES.md` (builder) or `review.json` (reviewer) beside the card, plus each owned file in the worktree for a builder. Never a folder. | `Assert-RunSettings` | Add a file the worker must change to `Owned files:`. |
| 21 | Command grants: only exact commands from a fixed list (`git status`, `git diff`, `git rev-parse HEAD`, `git log -1 --oneline`, `npm test`, `npm run test`/`build`/`typecheck`/`lint`/`check`, `npx tsc --noEmit`, `python recalc.py --check`, `node --test <files>`, `python -m pytest [-q] <files>`, `npx vitest run`/`related <files>`, a dated `git commit -m`, `git add -- <owned files>`). None at all for a read-only job. | `Test-NamedCommand` | Grant the exact command line the worker will type. |
| 22 | The settings deny writes to the settings file itself, and a read-only job denies writes to the worktree. | `Assert-RunSettings` | `deny: ["write_file(<settings file>)"]`, plus `write_file(<worktree>)` for a review. |
| 23 | The card folder and the worktree are not inside one another. No granted path passes through a link or junction. | `fire-agy-job.ps1`, `Get-PermissionPath` | Keep the card under `record` and the worktree in its own folder. |
| 24 | Antigravity 1.5.8 or newer. | `fire-agy-job.ps1` | Update Antigravity. |
| | **The Claude launcher, `fire-claude-job.ps1`** | | |
| 25 | The worker may read only Canon, its worktree and its card folder, and edit only its card folder and, for a builder, the worktree. | `fire-claude-job.ps1` | Copy an outside file into the card folder, or name it in Canon. |
| 26 | The worker's commands are a fixed list: `git status`, `log`, `diff`, `show`, `rev-parse`, `ls-files`; a builder also `git add`, `git commit`, `node`, `npm test`, `npm run`; a reviewer also `node --test`, `npm test`. `git -C`, `checkout`, `switch`, `reset`, `push` and network commands are denied. `npx`, `python`, `ls`, `cat` and `grep` are not on the list. | `fire-claude-job.ps1` | Name an `npm run` script, or pass the exact command with `-ExtraAllowed` (row 27). |
| 27 | `-ExtraAllowed` takes one literal command each: forward slashes, no wildcard, no shell syntax, no denied Git or network command. | `fire-claude-job.ps1` | `-ExtraAllowed 'npx vitest related src/a.ts --run'`. |
| 28 | `-AllowMerge` on a product checkout needs `GATE TARGET:` and `LANDS:` lines. | `fire-claude-job.ps1`, `tools\card_check.py` | Add both lines. |
| | **The Codex launcher, `fire-codex-job.ps1`** | | |
| 29 | `-CodexHome` must already hold `auth.json` and `config.toml`. | `fire-codex-job.ps1` | Log in once in that home first. |

## What the script cannot do

It cannot tell whether the quote is what the owner typed, whether the outcomes cover what was asked, or whether a reported observation is true. Canon reads the card against the owner's message before dispatch, and the independent reviewer checks the result. A passing card check means the card is well formed. It does not mean the work is right.

## Old cards

The old Codex form (`Runs on:` and thirteen fields) and the old Opus lane form (`# CARD:` and sections) still check with the same command, so old cards in the record stay readable. New cards use the one form. The Grok route keeps the old Codex form, because its cards withhold the owner's words on purpose.
