"""Cut <root> into pieces a worker can read, and give every message an id.

Only messages the owner typed or spoke. A long paste is cut to its opening for the worker; the full text stays in the pulled files.
Writes <root>/sort/chunks/chunk-NNN.txt and <root>/sort/ids.jsonl.
Step 2 of 4. No model is called.
An id is a message's place in time order, so labels stay good when newer messages are added. Each id row keeps a
fingerprint of its message's full text. If a pull would make an existing id point at a different message (an older
message turned up, even one in the same chat and second), the script stops and changes nothing, unless --renumber is
given (after which every message must be labeled again). Id rows written before fingerprints existed cannot be checked
that closely, so the script stops on them too until --adopt-ids is given: that accepts the existing ids after a
check by time, tool and chat only, and writes their fingerprints so every later run is checked in full.
Usage: python -I tools/words_chunks.py [--root <folder>] [--renumber | --adopt-ids]
"""
import glob
import hashlib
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
CHUNKS = os.path.join(SORT, "chunks")
LIMIT = 110_000
LONG, HEAD = 4000, 1500

def fingerprint(text):
    """A short fingerprint of a message's full text, to know an id still points at the same message."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


msgs = []
for path in sorted(glob.glob(os.path.join(ROOT, "*.jsonl"))):
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh):
            r = json.loads(line)
            if r["kind"] not in ("typed", "spoken"):
                continue
            msgs.append((r["when"], r["tool"], name, n, r))
msgs.sort(key=lambda m: (m[0], m[1]))
ids_file = os.path.join(SORT, "ids.jsonl")
if os.path.exists(ids_file) and "--renumber" not in sys.argv:
    with open(ids_file, encoding="utf-8") as fh:
        old = [json.loads(line) for line in fh]
    bare = sum(1 for o in old if "hash" not in o)
    if bare and "--adopt-ids" not in sys.argv:
        sys.exit(f"Stopped, nothing changed: {bare} existing id(s) carry no text fingerprint, so this run cannot prove they "
                 "still point at the same messages. If no older message has been pulled in since they were made, run "
                 "once with --adopt-ids to accept them and write their fingerprints. Otherwise use --renumber and label again.")
    moved = [o["id"] for o, m in zip(old, msgs) if (o["when"], o["tool"], o["chat"]) != (m[0], m[1], m[4]["chat"])
             or o.get("hash", fingerprint(m[4]["text"])) != fingerprint(m[4]["text"])]
    if moved or len(msgs) < len(old):
        sys.exit(f"Stopped, nothing changed: {len(moved)} existing id(s) would point at a different message "
                 f"(first {moved[0] if moved else 'none'}; {len(old)} ids before, {len(msgs)} messages now). "
                 "Labels are kept by id. Run with --renumber only if every message will be labeled again.")
os.makedirs(CHUNKS, exist_ok=True)
for old in glob.glob(os.path.join(CHUNKS, "*.txt")):
    os.remove(old)
chunk, size, num, cut = [], 0, 0, 0


def flush():
    global chunk, size, num
    if chunk:
        num += 1
        with open(os.path.join(CHUNKS, f"chunk-{num:03d}.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(chunk) + "\n")
    chunk, size = [], 0


with open(os.path.join(SORT, "ids.jsonl"), "w", encoding="utf-8") as ids:
    for i, (when, tool, name, n, r) in enumerate(msgs, 1):
        mid = f"m{i:05d}"
        text = r["text"]
        if len(text) > LONG:
            text = text[:HEAD] + f"\n[long message cut here for sorting; {len(r['text'])} characters in all]"
            cut += 1
        where = (r.get("where") or "").replace("\n", " ")[:140]
        block = f"### {mid} | {when} | {tool} | {where}\n{text}\n"
        if size + len(block) > LIMIT:
            flush()
        chunk.append(block)
        size += len(block)
        ids.write(json.dumps({"id": mid, "file": name, "line": n, "when": when, "tool": tool, "chat": r["chat"],
                              "chunk": num + 1, "hash": fingerprint(r["text"])}) + "\n")
flush()
print(f"messages {len(msgs)}, long ones cut {cut}, chunks {num}")
