# A worked example, start to finish

Everything in this folder is made up. The project is a page called Harbor Log, where a marina's dock crew logs arriving boats. The Harbor Log app itself is not in this repository. What is here is the paperwork one small job leaves behind, in the order it happens.

| Step | What happens | File |
|---|---|---|
| 1 | The owner talks to two different AI tools over two days. | [chat.md](chat.md) |
| 2 | A script pulls the owner's messages out of both tools' chat stores, word for word. No model. | [words/claude-2026-09.jsonl](words/claude-2026-09.jsonl), [words/codex-2026-09.jsonl](words/codex-2026-09.jsonl) |
| 3 | A script gives every typed message an id and drops the one message a script sent. No model. | [words/sort/chunks/chunk-001.txt](words/sort/chunks/chunk-001.txt) |
| 4 | A model reads the chunk once and writes one label line per message: project, kind, a short gist. This is the only model step. | [words/sort/labels/chunk-001.tsv](words/sort/labels/chunk-001.tsv) |
| 5 | A script builds the journal from the labels, copying the owner's text exactly. No model. | [by project](words/journal/by-project/harbor-log.md), [by day](words/journal/by-day/2026-09.md), [the check](words/journal/CHECK.md) |
| 6 | The ruling that matters becomes a numbered decision that quotes the dated words. The next day the owner changes it, and the change is added as a dated amendment. | [decisions/0001-a-saved-arrival-is-never-edited.md](decisions/0001-a-saved-arrival-is-never-edited.md) |
| 7 | A first draft of the work card is refused by the card checker, with a fix line for each problem. | [job/CARD-refused.md](job/CARD-refused.md), [job/REFUSAL.txt](job/REFUSAL.txt) |
| 8 | The corrected card passes. It quotes the owner's dated words and numbers each outcome with how it is proved. The file shows the card as it stood at the end: its third quote and third outcome were added on the second day, when the owner amended the decision, which is why the builder's first return in step 9 does not cover outcome 3. | [job/CARD.md](job/CARD.md) |
| 9 | The builder (one vendor's model) returns its work. | [job/OUTPUT.md](job/OUTPUT.md) |
| 10 | The reviewer (a different vendor's model, read only) tries each outcome before reading the builder's claims. It fails outcome 2 and writes the failing case. | [job/REVIEW-1.json](job/REVIEW-1.json) |
| 11 | The failed outcome goes back to the builder with that case. Nothing is asked of the owner. | [job/REPAIR.md](job/REPAIR.md) |
| 12 | The reviewer rechecks. All three outcomes pass, and it names what nobody has checked yet. | [job/REVIEW-2.json](job/REVIEW-2.json) |

## Run it yourself

From the top folder of this repository:

```
python tools/rebuild_journal.py --root example/words
python tools/card_check.py example/job/CARD.md
python tools/card_check.py example/job/CARD-refused.md
```

The first rebuilds steps 3 and 5 from the files of steps 2 and 4 and writes the same pages that are committed here. The second prints `PASS`. The third prints the refusal saved in `job/REFUSAL.txt` and exits with code 1.

## What to notice

- The reviewer found a real hole the builder's own tests did not cover: the edit and delete routes were closed, but the save call could still overwrite an entry. That is the reason the reviewer is always a different model.
- The owner's question at 09:14 ("What happens if two people log the same boat?") was never turned into a card. It is not lost. It is in the journal by day, and the last review names it as unchecked.
- When the owner changed the rule on the second day, nothing was rewritten. The decision gained a dated amendment and the card gained a third quoted line.
