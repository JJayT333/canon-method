# Repair 1 (Opus), 2026-09-15

Sent back with the reviewer's failing case, word for word. Same card, same branch. Nothing was asked of the owner.

1. Outcome 2: save() now refuses an id that already exists. The reviewer's case `test_saved_arrival_cannot_be_overwritten` is kept in the test file and passes.
2. Outcome 3: the boat name may be changed by the person who logged the arrival for ten minutes after the save. Every other field is refused at any time. The change writes its own log line. Three tests: at minute 9, at minute 11, and the slip at minute 1.

Checks run: `python -m pytest app/arrivals/tests -q`, 11 passed.

UNFINISHED_ITEMS: NONE
STATUS: COMPLETE
