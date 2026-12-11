# The journal: chain of title for decisions

In land work, nobody takes your word for who owns a tract. You show the chain: the recorded documents, an index that lets you find them, and a runsheet where every entry cites its volume and page. Canon keeps the same kind of chain for the instructions given to AI agents.

| In a title chain | In Canon | Where |
|---|---|---|
| The recorded documents | Every message the owner typed, kept exactly as typed | `<root>/*.jsonl` |
| The index | The journal: one page per project, one page per month | `<root>/journal/` |
| The instruments that matter | Numbered decisions, each quoting the dated words it rests on | a `decisions` folder |
| The runsheet entry that cites volume and page | A work card that quotes the owner's dated words | the job's `CARD.md` |

So when someone asks "why does the software do this", the answer is a path: this code came from this card, the card quotes these words, the words are message m00002 typed on this date, and here is the decision that was made from them and the amendment that changed it a day later.

## How it is built

Four scripts and one labeling pass, run in this order. `<root>` is any folder you choose (`--root`, or the `CANON_WORDS_ROOT` setting).

| Step | Script | What it does | Calls a model? |
|---|---|---|---|
| 1 | `tools/pull_words.py` | Reads the chat stores that Claude Code, Codex and Antigravity already keep on the computer and writes every message the owner sent to plain files, one per tool and month (a very large month is split into numbered parts). It only reads the stores. | No |
| 2 | `tools/words_chunks.py` | Gives every typed message an id and cuts the pile into pieces small enough to read in one pass. | No |
| 3 | `tools/words_origin.py` | A second pass over the Claude messages only: reads those ids and marks any that was really sent by a script or a headless job, so it is never shown as the owner's words. Codex messages are sorted that way in step 1. Antigravity keeps no origin stamp, so every Antigravity message is treated as typed. | No |
| 4 | a labeling worker | Reads each piece once and writes one line per message: its id, a project, a kind (ruling, order, correction, idea, question, fact, answer, paste) and a short gist. | **Yes: each message is read once, by the one worker that has its piece** |
| 5 | `tools/words_journal.py` | Builds the journal pages from those labels and writes a check page listing anything unlabeled or labeled twice. If a message has no label it exits with an error, so a gap cannot pass quietly. The owner's text is copied from the pulled files, never from the model. | No |

## Keeping it current without sorting it all again

1. Run steps 1 and 2. An id is a message's place in time order, so newer messages get new ids and the old ids stay put. Each id keeps a fingerprint of its message's text. If a pull would make an existing id point at a different message, step 2 stops and changes nothing, because existing labels would then sit on the wrong text.
2. Run `tools/words_todo.py`. It writes only the unlabeled messages to `<root>/sort/todo/`.
3. One worker labels each piece, on the instructions below.
4. Run steps 3 and 5.

If step 5 says a label line could not be read, open the label file it names and look at the line. If it is a real message's label cut short, either complete it by hand, after which step 5 passes, or delete it and run `tools/words_todo.py` again, which then lists that message as waiting for a worker. If the line names an id that does not exist, it labels nothing: delete it, and step 5 passes with nothing waiting. Each run of that script clears its own earlier pieces first.

The cost follows the number of new messages, not the size of the record.

## What it costs

- The transcripts already exist on disk. Pulling them is free.
- The working record behind this method, more than fifteen thousand typed messages, was labeled in one pass: one worker per piece, on a mid-size model at medium effort, each reading only its own piece. No message has been read by a model for sorting since.
- A model reads each message one time, to sort it. It writes a label and a gist of a few words, and the gist is shown only as a gist. Wherever the owner's words are shown, they are copied from the pulled files.
- Because the owner's words are never rewritten, there is no summary to drift, and nothing has to be regenerated when a model changes.
- An earlier version of this method had each chat write a daily journal by hand as it worked. That spent tokens on ceremony and was cut. The rules page now says so in one line: no daily journal ceremony.

## The labeling instructions

One worker per piece. `<piece>` is the piece file and `<labels>` the file it writes. The project list is yours; each name should come with the words that mark it.

> You are labeling messages that one person typed or dictated to AI tools. Read only this one file, in full: `<piece>`
>
> Each message starts with a header line: `### <id> | <date time> | <tool> | <where the chat was>`. The text follows until the next header. Neighboring messages from the same chat give context for short replies. A message marked "long message cut here" is mostly pasted material.
>
> Write exactly one line per message, in the same order, to this new file: `<labels>`
>
> Line format, four fields separated by a TAB character, no header line, no quotes: `id<TAB>project<TAB>kind<TAB>gist`
>
> project is exactly one of the names in the project list, or `personal`, or `unclear`.
>
> kind is exactly one of: `ruling` (a decision or standing instruction about how something is to be from now on), `order` (do this now), `correction` (the owner says something went wrong or was done wrong), `idea` (a plan, a design thought or thinking out loud), `question`, `fact` (a fact the owner states about a person, a company or the world), `answer` (a short reply or pick such as "1", "yes", "go"), `paste` (mostly pasted material or another model's text).
>
> If a message is several kinds, pick the one that matters most later: ruling over correction over idea over order. gist is the owner's point in plain words, at most 15 words, no tab characters, no line breaks. Do not soften or clean up the meaning.
>
> Label every message, skip none, invent none. Then count: the number of lines in your file must equal the number of `### m` headers in the piece. Fix it if not. Do not read or change any other file. Return the piece number, the headers counted and the lines written.

The count at the end is what lets a script, not a person, confirm the worker skipped nothing. Step 5 checks it again and fails if any message has no label.

## What a decision looks like

A decision is a short file: the date, the owner's words in quotes with the id of the message they came from, the ruling in numbered lines, the reason, and dated amendments underneath when the owner changes course. Nothing is edited away. See `example/decisions/0001-a-saved-arrival-is-never-edited.md`.

## Try it

```
python tools/rebuild_journal.py --root example/words
```

That one command runs steps 2 and 5.

It rebuilds the example journal from a made-up two-day chat. The label file a model would have written is already there, at `example/words/sort/labels/chunk-001.tsv`.

## Limits

- `pull_words.py` knows three chat stores and their current file layouts. A new tool or a changed layout needs a new reader function.
- Telling the owner's messages from machine-sent ones depends on the stamps each tool keeps. Claude Code and Codex keep them. Antigravity does not, so a job sent through Antigravity would be read as typed.
- An older Claude message with no origin stamp is kept as the owner's unless it opens like a job sheet (for example "You are the builder" or "# CARD:"). A machine-sent message with no stamp and an ordinary opening would be read as typed.
- Two messages with the very same text, in one chat and the same second, with different origin stamps cannot be told apart. Neither is shown as the owner's words.
- In the by-day pages, the short line after each entry is a model's gist, not a quotation. The owner's words are quoted only in the by-project pages.
- A Codex message whose thread is missing from Codex's own thread list is filed as sent by a script, because the list is what says who started a thread. If that message already had an id, step 2 then stops and changes nothing, so the journal is not altered silently; the pull itself does not catch it.
- The journal copies the owner's words, with three mechanical changes and no others: the wrapper text an app puts around a message is dropped, a list of attached files is shortened to their names, and a quotation longer than 4,000 characters is cut with a note saying where the full text is.
- A row in a chat store that is not valid JSON is skipped without failing the pull, because a chat that is being written at that moment can end in a half-written row. If such a row was a message that already had an id, step 2 then stops, as above.
- The label is a model's judgment. A message can be filed under the wrong project or kind. The text itself is never wrong, because it is never retyped.
- The scripts do not decide what becomes a numbered decision. A person or the working chat does, and the decision must quote the dated words.
