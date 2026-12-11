# Builder's return (Opus), 2026-09-14

Branch work/arrival-form, one commit over Base.

1. Outcome 1: the form sends the typed tie-up time and the save call stores it. Test `test_saved_time_is_the_typed_time` passes.
2. Outcome 2: the edit and delete routes refuse a saved arrival. Tests `test_edit_refused` and `test_delete_refused` pass.
3. Outcome 3: was not on the card when this was built. It was added on 2026-09-15 by the amendment to Decision 0001.

Checks run: `python -m pytest app/arrivals/tests -q`, 7 passed.

UNFINISHED_ITEMS: NONE
STATUS: COMPLETE
