# The chat this example starts from

Made up for this example. The owner runs the dock office at a small marina and is building a page called Harbor Log. Only the owner's side is shown, because only the owner's side is ever kept as a source.

**2026-09-14, in Claude**

- 09:02 "I run the dock office at a small marina. I want one page where the crew logs each boat as it comes in: boat name, slip, the time it tied up, and who logged it."
- 09:10 "Rule: an arrival is never edited or deleted once it is saved. If the crew gets one wrong they add a correction entry that points at the first one. I have to be able to show the harbor master exactly what was written at the time."
- 09:14 "What happens if two people log the same boat?"
- 09:31 "Slips are lettered and numbered, A1 through C24. There are 72 of them."
- 10:05 "No, that is wrong. The time has to be the time the boat tied up, typed in by the crew, not the time somebody pressed save. On a busy day they log an hour late."
- 10:20 "Go ahead and build the arrival form."

**2026-09-15, in Codex**

- 08:40 "Review what the other model built yesterday. Do not change anything."
- 09:12 "One exception to the no edit rule. For ten minutes after saving, the person who logged it can fix a typo in the boat name, and only the boat name. After that it is a correction entry like everything else."
- 09:30 "Yes."
