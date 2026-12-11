"""Mark which pulled Claude messages were not typed by the owner (sent by a script, a headless run or a notice).

Claude Code stamps each message with where it came from. This reads that stamp from the chats and writes
<root>/sort/not-owner.txt (ids the journal must not show as the owner's words) and origin-unknown.txt
(older messages with no stamp; kept as the owner's unless they read like a job sheet).
Step 3 of 4, after words_chunks.py, whose ids it reads. No model is called.
Only Claude rows get this second pass. Codex messages are sorted into typed or sent-by-a-script when they are pulled.
Antigravity keeps no such stamp, so every Antigravity message is treated as typed.
Usage: python -I tools/words_origin.py [--root <folder>]
"""
import datetime
import glob
import hashlib
import json
import os
import re
import sys

HOME = os.path.expanduser("~")


def words_root():
    """Where the pulled words live: --root <folder>, or CANON_WORDS_ROOT, or record/owner-words in this repository."""
    if "--root" in sys.argv:
        return os.path.abspath(sys.argv[sys.argv.index("--root") + 1])
    return os.environ.get("CANON_WORDS_ROOT") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "record", "owner-words")

SORT = os.path.join(words_root(), "sort")
JOB = re.compile(r"^\s*(You are (Opus|Sonnet|Haiku|Fable|Claude|a |an |the )|READ-ONLY REVIEW|Review this change for|"
                 r"# (CARD|Card|JOB|Job)\b|CARD:|STATUS:|<teammate-message|<cross-session)", re.I)


def whole(text):
    """A fingerprint of a message's whole text."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def local(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M:%S")


stamp = {}
for path in glob.glob(os.path.join(HOME, ".claude", "projects", "*", "*.jsonl")):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"type":"user"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("type") != "user":
                continue
            c = (o.get("message") or {}).get("content")
            text = c if isinstance(c, str) else "\n".join(
                b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text")
            origin = (o.get("origin") or {}).get("kind") if isinstance(o.get("origin"), dict) else None
            # The same key the puller writes: the session id (or the file name when a row has none),
            # and the local second (or the puller's zero time when a row has no readable timestamp).
            try:
                when = local(o["timestamp"])
            except (KeyError, ValueError, AttributeError):
                when = "0000-00-00 00:00:00"
            key = (o.get("sessionId") or os.path.basename(path)[:-6], when)
            # Two messages can land in the same chat in the same second, so every stamp at a key is kept.
            stamp.setdefault(key, []).append((o.get("entrypoint"), origin, whole(text), text.strip()[:300]))

pulled = {}


def pulled_text(r):
    """The pulled message this id points at: a fingerprint of its whole text, and its opening."""
    if r["file"] not in pulled:
        with open(os.path.join(os.path.dirname(SORT), r["file"]), encoding="utf-8") as fh:
            pulled[r["file"]] = [(whole(t), t.strip()[:300]) for t in (json.loads(line)["text"] for line in fh)]
    return pulled[r["file"]][r["line"]]


not_owner, unknown, human, nomatch = [], [], 0, 0
with open(os.path.join(SORT, "ids.jsonl"), encoding="utf-8") as fh:
    for line in fh:
        r = json.loads(line)
        if r["tool"] != "claude":
            continue
        # A stamp counts only when it sits at this message's chat and second AND carries this message's whole text.
        mark, head = pulled_text(r)
        found = [s for s in stamp.get((r["chat"], r["when"]), []) if s[2] == mark]
        if not found:
            # No stamp for this message. It stays the owner's unless it reads like a job sheet.
            if JOB.search(head):
                not_owner.append((r["id"], "not matched to a chat row, reads like a job sheet"))
            nomatch += 1
            continue
        if len({s[:2] for s in found}) > 1:
            # The very same text twice in one chat and second, with different stamps: they cannot be told apart,
            # so neither is shown as the owner's words.
            not_owner.append((r["id"], "same text and second as another message, stamps differ"))
            continue
        entry, origin, _, head = found[0]
        if entry != "claude-desktop" and entry is not None:
            not_owner.append((r["id"], f"sent through {entry}"))
        elif origin not in (None, "human"):
            not_owner.append((r["id"], f"origin {origin}"))
        elif origin is None and JOB.search(head):
            not_owner.append((r["id"], "no stamp, reads like a job sheet"))
        elif origin is None:
            unknown.append(r["id"])
        else:
            human += 1
with open(os.path.join(SORT, "not-owner.txt"), "w", encoding="utf-8") as fh:
    fh.write("# Claude message ids not typed by the owner. The journal lists them by day as a job, never as the owner's words.\n")
    for mid, why in not_owner:
        fh.write(f"{mid}\t{why}\n")
with open(os.path.join(SORT, "origin-unknown.txt"), "w", encoding="utf-8") as fh:
    fh.write("# Older Claude messages with no origin stamp. Treated as the owner's.\n" + "\n".join(unknown) + "\n")
print(f"stamped human: {human}; not the owner's: {len(not_owner)}; no stamp, kept as the owner's: {len(unknown)}; not matched: {nomatch}")
import collections
print(collections.Counter(w for _, w in not_owner).most_common())
