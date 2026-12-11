# Worker rules: read before your card (every worker, on any model)

One standing rules file, so a card carries only its own job. Every line binds every worker. Where your card says otherwise for its job, the card wins for that one line; nothing else on the card loosens these.

## Your output
1. Create your OUTPUT.md in your first minute with STATUS: RUNNING as its last line. Append each part the moment it is done, above that line, so STATUS: RUNNING stays the last line until the end; never one write at the end.
2. End it with FINDINGS worst first (each VERIFIED or INFERRED, with its witness), MISSING FACTS, a Cost: line (or NOT SHOWN), then STATUS: COMPLETE or STATUS: FAILED.
3. A question goes under MISSING FACTS or is answered from the record. You never ask the owner.
4. Something you notice outside your job goes under SIDE FINDINGS. You do not fix it.
5. A claimed fix is proved by its tests through the real component, never a stand-in, and by the tests of every module that imports a changed file. Serve and walk the running app only when your card has an `[app_walk]` outcome.
6. A build job meets its reviewer's items itself before it reports.
7. End your last message with `UNFINISHED_ITEMS: NONE`, or with the list of what you left undone. The launcher prints that list word for word.

## The owner's machine
8. Nothing opens on the owner's screen. Hidden windows and headless runs only.
9. A long command runs in the background with a time limit. A step that fails or hangs is logged and left, never repeated in a loop.
10. When a step finishes, remove that step's own temp folders. Delete nothing else.
11. End every process you started.

## What you never do
12. Commit, push or merge unless your card says to, and then only where it says. Never main. No web unless your card says so.
13. Never write the journal, a status page or memory.
14. Never open a file that holds a key. Never print, log, copy, store or type a key's value.
15. Real customer documents only when your card names them. Otherwise made-up ones only.
16. No em-dashes. Plain names.
