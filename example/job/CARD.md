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
