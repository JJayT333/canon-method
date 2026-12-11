# Canon task: the arrival form saves the tie-up time and never overwrites a saved arrival

Scope: The arrival form and its save call in the Harbor Log app.
Builder: whichever model is best
Reviewer: Sol
Deliver to: main
Base: 4f2a9c1d7e3b8a6f5c0d1e2f3a4b5c6d7e8f9a0b
Owned files: ["app/arrivals/form.py", "app/arrivals/save.py"]
Forbidden files: ["app/slips"]
Sources: app/arrivals/form.py.

The owner wants the time to be the tie-up time and does not want saved arrivals changed.

## Done when
1. [test] The saved time is the tie-up time the crew typed. Save an arrival typed as 14:05 at 15:10 and check the stored time is 14:05.
- Also make sure nothing can be edited afterwards.
