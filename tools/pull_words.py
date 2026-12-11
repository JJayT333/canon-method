"""Pull every message the owner sent, from every chat store on this computer, into one folder of plain files.

Reads only. Sources: Claude Code chats, the Codex history file, Antigravity chats.
Run again any time; it rewrites its own output folder from the sources, which are never touched.
Step 1 of 4. No model is called.
Usage: python -I tools/pull_words.py [--root <folder>]
"""
import collections
import datetime
import glob
import json
import os
import sqlite3
import sys

HOME = os.path.expanduser("~")


def words_root():
    """Where the pulled words live: --root <folder>, or CANON_WORDS_ROOT, or record/owner-words in this repository."""
    if "--root" in sys.argv:
        return os.path.abspath(sys.argv[sys.argv.index("--root") + 1])
    return os.environ.get("CANON_WORDS_ROOT") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "record", "owner-words")

OUT = words_root()
SKIP_STARTS = ("<command-", "<local-command", "<task-notification", "<system-reminder", "<side-sessions-event",
               "<ci-monitor-event", "Caveat:", "[Request interrupted", "<bash-", "<user-memory-input")
rows = collections.defaultdict(list)
counts = collections.Counter()


def local(dt):
    return dt.astimezone().strftime("%Y-%m-%d %H:%M:%S")


def add(tool, when, chat, where, kind, text):
    text = text.strip()
    if not text:
        return
    rows[(tool, when[:7])].append({"when": when, "tool": tool, "chat": chat, "where": where, "kind": kind,
                                   "chars": len(text), "text": text})
    counts[(tool, kind)] += 1


def claude():
    root = os.path.join(HOME, ".claude", "projects")
    seen = set()
    unreadable = []
    for path in glob.glob(os.path.join(root, "*", "*.jsonl")):
        project = os.path.basename(os.path.dirname(path))
        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError as e:
            unreadable.append(f"{path}: {e}")
            continue
        with fh:
            for line in fh:
                if '"type":"user"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("type") != "user" or o.get("isMeta") or o.get("isSidechain") or o.get("isCompactSummary"):
                    continue
                uid = o.get("uuid")
                if uid in seen:
                    continue
                c = (o.get("message") or {}).get("content")
                if isinstance(c, str):
                    text = c
                elif isinstance(c, list):
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                        continue
                    text = "\n".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
                else:
                    continue
                if not text.strip() or text.lstrip().startswith(SKIP_STARTS):
                    continue
                seen.add(uid)
                try:
                    when = local(datetime.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")))
                except (KeyError, ValueError, AttributeError, TypeError):  # missing, null or unreadable
                    when = "0000-00-00 00:00:00"
                # Claude Code stamps where a message came from. Only a desktop message with a human stamp
                # (or an old one with no stamp) counts as typed by the owner; headless and script sends do not.
                origin = o.get("origin")
                origin = origin.get("kind") if isinstance(origin, dict) else None
                typed = o.get("entrypoint") in (None, "claude-desktop") and origin in (None, "human")
                add("claude", when, o.get("sessionId") or os.path.basename(path)[:-6], o.get("cwd") or project,
                    "typed" if typed else "job sent by a script or another model", text)
    _claude_unreadable(unreadable)


def _claude_unreadable(unreadable):
    if unreadable:
        raise OSError(f"{len(unreadable)} Claude chat file(s) could not be opened, first {unreadable[0]}")


def codex():
    def ro(name):
        p = os.path.join(HOME, ".codex", name).replace("\\", "/")
        return sqlite3.connect("file:" + p + "?mode=ro", uri=True)
    if not os.path.exists(os.path.join(HOME, ".codex", "thread_history_1.sqlite")):
        print("codex: no chat store on this computer, skipped")
        return
    threads = {}
    try:
        for r in ro("state_5.sqlite").execute(
                "select id, cwd, title, thread_source, originator from threads"):
            threads[r[0]] = r[1:]
    except sqlite3.Error as e:
        # Without the thread list every Codex message would be filed as sent by a script. Fail the pull instead.
        raise OSError(f"the Codex thread list could not be read: {e}") from e
    hands = {"Codex Desktop", "codex_work_desktop", "codex-tui", "codex-chrome-extension-sidepanel"}
    con = ro("thread_history_1.sqlite")
    for tid, ms, js in con.execute(
            "select thread_id, created_at_ms, item_json from thread_items where item_type='userMessage'"):
        try:
            o = json.loads(js)
        except ValueError:
            continue
        text = "\n".join(b.get("text", "") for b in o.get("content", []) if isinstance(b, dict) and b.get("type") == "text")
        cwd, title, src, orig = threads.get(tid, ("", "", None, None))
        kind = "typed" if (orig in hands and src in ("user", "realtime_voice", "voice_chat", "chatgpt_handoff", None)) \
            else "job sent by a script or another model"
        when = local(datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc))
        add("codex", when, tid, (title + " | " + cwd).strip(" |"), kind, text)
    bad_voice = []
    try:
        for tid, ms, typ, js in con.execute(
                "select thread_id, created_at_ms, item_type, item_json from thread_realtime_items"):
            if "user" not in typ.lower():
                continue
            try:
                o = json.loads(js)
                text = o.get("text") or o.get("transcript") or json.dumps(o.get("content", ""))
                when = local(datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc))
            except (ValueError, TypeError, AttributeError, OverflowError, OSError):
                # One voice row that cannot be read must not cost the rows after it. Counted, and it fails the pull.
                bad_voice.append(tid)
                continue
            add("codex", when, tid, "voice", "spoken", str(text))
    except sqlite3.Error as e:
        if "no such table" not in str(e):
            raise OSError(f"the Codex voice items could not be read: {e}") from e
        print("codex: this version keeps no voice items, skipped")
    if bad_voice:
        raise OSError(f"{len(bad_voice)} Codex voice row(s) could not be read, first in thread {bad_voice[0]}")


def antigravity():
    ag = os.path.join(HOME, ".gemini", "antigravity")
    titles = {}
    try:
        p = os.path.join(ag, "conversation_summaries.db").replace("\\", "/")
        for cid, title, ws in sqlite3.connect("file:" + p + "?mode=ro", uri=True).execute(
                "select conversation_id, title, workspace_uris from conversation_summaries"):
            titles[cid] = (title + " | " + (ws or "")).strip(" |")
    except sqlite3.Error as e:
        print("antigravity titles not read:", e)
    for d in glob.glob(os.path.join(ag, "brain", "*")):
        cid = os.path.basename(d)
        logs = os.path.join(d, ".system_generated", "logs")
        path = os.path.join(logs, "transcript_full.jsonl")
        if not os.path.exists(path):
            path = os.path.join(logs, "transcript.jsonl")
        if not os.path.exists(path):
            counts[("antigravity", "chat with no transcript file")] += 1
            continue
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"USER_INPUT"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if o.get("type") != "USER_INPUT":
                    continue
                text = o.get("content") or ""
                if not isinstance(text, str):
                    text = json.dumps(text)
                a, b = text.find("<USER_REQUEST>"), text.find("</USER_REQUEST>")
                if a != -1 and b != -1:
                    text = text[a + 14:b]
                try:
                    when = local(datetime.datetime.fromisoformat(o["created_at"].replace("Z", "+00:00")))
                except (KeyError, ValueError, AttributeError, TypeError):
                    when = "0000-00-00 00:00:00"
                add("antigravity", when, cid, titles.get(cid, ""), "typed", text)


def main():
    for step in (claude, codex, antigravity):
        try:
            step()
        except Exception as e:  # one store failing must not lose the others
            print(step.__name__, "FAILED:", repr(e))
            counts[(step.__name__, "FAILED")] += 1
    if any(kind == "FAILED" for _, kind in counts):
        # An incomplete pull never replaces a complete one.
        print("Pull incomplete. Nothing was written and the earlier pull was left as it was.")
        return 1
    os.makedirs(OUT, exist_ok=True)
    for old in glob.glob(os.path.join(OUT, "*.jsonl")):
        os.remove(old)
    lines = ["# Owner words, pulled " + local(datetime.datetime.now(datetime.timezone.utc)), "",
             "One line per message, oldest first, one file per tool and month. Made by tools/pull_words.py.",
             "Not sorted by project and not journaled yet.", "", "| file | messages | characters |", "|---|---|---|"]
    for (tool, month), items in sorted(rows.items()):
        items.sort(key=lambda r: r["when"])
        # The commit check refuses files over 5 MB, so a big month is written in parts.
        parts, size = [[]], 0
        for r in items:
            row = json.dumps(r, ensure_ascii=False) + "\n"
            n = len(row.encode("utf-8"))
            if parts[-1] and size + n > 4_500_000:
                parts.append([])
                size = 0
            parts[-1].append(row)
            size += n
        for i, part_rows in enumerate(parts, 1):
            name = f"{tool}-{month}.jsonl" if len(parts) == 1 else f"{tool}-{month}-p{i}.jsonl"
            with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as fh:
                fh.writelines(part_rows)
        lines.append(f"| {tool}-{month} ({len(parts)} file{'s' if len(parts) > 1 else ''}) | {len(items)} | "
                     f"{sum(r['chars'] for r in items)} |")
    lines += ["", "## Counts by kind", ""]
    for (tool, kind), n in sorted(counts.items()):
        lines.append(f"- {tool}, {kind}: {n}")
    with open(os.path.join(OUT, "SUMMARY.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    # A store that could not be read means the pull is incomplete. Say so in the exit code.
    return 1 if any(kind == "FAILED" for _, kind in counts) else 0


if __name__ == "__main__":
    sys.exit(main())
