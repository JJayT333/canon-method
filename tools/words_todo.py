"""List only the messages that have no label yet, and cut only those into pieces for a labeling worker.

Run after pull_words.py and words_chunks.py have taken in new messages. Existing ids, chunks and labels are
left exactly as they are, so the cost of keeping the journal current follows the number of new messages, not the size
of the whole record. No model is called. A worker labels each piece into sort/labels/todo-<stamp>-NNN.tsv, then
words_journal.py rebuilds the pages.
Writes sort/todo/todo-<stamp>-NNN.txt and prints how many messages are waiting.
Usage: python -I tools/words_todo.py [--root <folder>]
"""
import datetime
import glob
import json
import os
import sys


def words_root():
    """Where the pulled words live: --root <folder>, or CANON_WORDS_ROOT, or record/owner-words in this repository."""
    if "--root" in sys.argv:
        return os.path.abspath(sys.argv[sys.argv.index("--root") + 1])
    return os.environ.get("CANON_WORDS_ROOT") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "record", "owner-words")

ROOT = words_root()
SORT = os.path.join(ROOT, "sort")
TODO = os.path.join(SORT, "todo")
LIMIT = 110_000
LONG, HEAD = 4000, 1500

labeled = set()
for path in glob.glob(os.path.join(SORT, "labels", "*.tsv")):
    with open(path, encoding="utf-8", errors="replace") as fh:
        # The same rule the journal uses: a label line needs all four fields, or the message is still waiting.
        labeled |= {parts[0] for parts in (line.rstrip("\r\n").split("\t") for line in fh) if len(parts) >= 4}
with open(os.path.join(SORT, "ids.jsonl"), encoding="utf-8") as fh:
    waiting = [r for r in map(json.loads, fh) if r["id"] not in labeled]
# Pieces from an earlier run are this script's own output and are out of date now: clear them, so a worker is never
# handed a message that already has its label.
for stale in glob.glob(os.path.join(TODO, "todo-*.txt")):
    os.remove(stale)
if not waiting:
    print("messages waiting for a label: 0")
    sys.exit(0)
texts = {}


def row_of(r):
    if r["file"] not in texts:
        with open(os.path.join(ROOT, r["file"]), encoding="utf-8") as fh:
            texts[r["file"]] = [json.loads(line) for line in fh]
    return texts[r["file"]][r["line"]]


os.makedirs(TODO, exist_ok=True)
stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
piece, size, num = [], 0, 0


def flush():
    global piece, size, num
    if piece:
        num += 1
        with open(os.path.join(TODO, f"todo-{stamp}-{num:03d}.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(piece) + "\n")
    piece, size = [], 0


for r in waiting:
    row = row_of(r)
    text = row["text"]
    if len(text) > LONG:
        text = text[:HEAD] + f"\n[long message cut here for sorting; {len(row['text'])} characters in all]"
    where = (row.get("where") or "").replace("\n", " ")[:140]
    block = f"### {r['id']} | {r['when']} | {r['tool']} | {where}\n{text}\n"
    if size + len(block) > LIMIT:
        flush()
    piece.append(block)
    size += len(block)
flush()
print(f"messages waiting for a label: {len(waiting)}, pieces written: {num}, in {TODO}")
