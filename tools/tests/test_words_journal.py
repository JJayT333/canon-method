"""The journaling scripts, run on made-up chats in a temp folder. No real chat store is read: HOME points at the temp folder."""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1]
JOB = "You are the builder on this card. Write OUTPUT.md first."
SAID = "Keep the log append only."
STAMP = "2026-09-14T15:00:00Z"
WHEN = datetime.datetime.fromisoformat(STAMP.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def run(script, root, home, *more):
    env = dict(os.environ, USERPROFILE=str(home), HOME=str(home))
    return subprocess.run([sys.executable, "-I", str(TOOLS / script), "--root", str(root), *more], env=env,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)


def pulled_row(when, kind, text, chat="chat-1"):
    return json.dumps({"when": when, "tool": "claude", "chat": chat, "where": "x", "kind": kind, "chars": len(text), "text": text})


def claude_line(text, origin, session=True, stamp=STAMP):
    row = {"type": "user", "entrypoint": "claude-desktop", "message": {"content": text}}
    if stamp:
        row["timestamp"] = stamp
    if session:
        row["sessionId"] = "chat-1"
    if origin:
        row["origin"] = {"kind": origin}
    return json.dumps(row, separators=(",", ":"))  # compact, as Claude Code writes its chat files


def folders(tmp_path, chat_lines):
    home, root = tmp_path / "home", tmp_path / "words"
    store = home / ".claude" / "projects" / "p"
    store.mkdir(parents=True)
    (root / "sort" / "labels").mkdir(parents=True)
    (root / "sort" / "projects.txt").write_text("demo\n", encoding="utf-8")
    if chat_lines:
        (store / "chat-1.jsonl").write_text("\n".join(chat_lines) + "\n", encoding="utf-8")
    return home, root


def not_owner(root):
    return (root / "sort" / "not-owner.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("session", [True, False])
def test_same_second_job_prompt_is_never_quoted_as_the_owner(tmp_path, session):
    # Without a session id in the chat file, both scripts fall back to the file name as the chat id.
    home, root = folders(tmp_path, [claude_line(SAID, "human", session), claude_line(JOB, None, session)])
    (root / "claude-2026-09.jsonl").write_text(pulled_row(WHEN, "typed", SAID) + "\n" + pulled_row(WHEN, "typed", JOB) + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    origin = run("words_origin.py", root, home)
    assert origin.returncode == 0, origin.stderr
    assert "m00002" in not_owner(root) and "m00001" not in not_owner(root)
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tdemo\truling\tAppend only\nm00002\tdemo\truling\tA job prompt\n", encoding="utf-8")
    assert run("words_journal.py", root, home).returncode == 0
    page = (root / "journal" / "by-project" / "demo.md").read_text(encoding="utf-8")
    assert SAID in page and JOB not in page


def test_a_job_prompt_with_no_timestamp_is_never_quoted_as_the_owner(tmp_path):
    home, root = folders(tmp_path, [claude_line(JOB, None, stamp=None)])
    # The puller writes its zero time for a row with no timestamp.
    (root / "claude-0000-00.jsonl").write_text(pulled_row("0000-00-00 00:00:00", "typed", JOB) + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    assert run("words_origin.py", root, home).returncode == 0
    assert "m00001" in not_owner(root)
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tdemo\truling\tA job prompt\n", encoding="utf-8")
    assert run("words_journal.py", root, home).returncode == 0
    assert JOB not in (root / "journal" / "by-project" / "demo.md").read_text(encoding="utf-8")


def test_an_unmatched_job_sheet_is_never_quoted_as_the_owner(tmp_path):
    # The chat store holds nothing for this message, as after a chat file was removed.
    home, root = folders(tmp_path, [])
    (root / "claude-2026-09.jsonl").write_text(pulled_row("2026-09-14 09:00:00", "typed", "# CARD: build the arrival form") + "\n"
                                                + pulled_row("2026-09-14 09:01:00", "typed", SAID) + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    assert run("words_origin.py", root, home).returncode == 0
    assert "m00001" in not_owner(root) and "m00002" not in not_owner(root)


def test_a_job_sheet_does_not_borrow_another_message_stamp(tmp_path):
    # Its own chat row is gone; a typed message in the same chat and second still has its human stamp.
    home, root = folders(tmp_path, [claude_line(SAID, "human")])
    (root / "claude-2026-09.jsonl").write_text(pulled_row(WHEN, "typed", SAID) + "\n" + pulled_row(WHEN, "typed", JOB) + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    assert run("words_origin.py", root, home).returncode == 0
    assert "m00002" in not_owner(root) and "m00001" not in not_owner(root)


def test_a_missing_label_fails_the_journal(tmp_path):
    home, root = folders(tmp_path, [])
    (root / "claude-2026-09.jsonl").write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n"
                                                + pulled_row("2026-09-14 09:01:00", "typed", "Two.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tunclear\tfact\tOne\n", encoding="utf-8")
    done = run("words_journal.py", root, home)
    assert done.returncode != 0 and "not labeled" in done.stderr
    assert "not labeled: 1" in (root / "journal" / "CHECK.md").read_text(encoding="utf-8")


def test_only_unlabeled_messages_go_to_a_worker(tmp_path):
    home, root = folders(tmp_path, [])
    pulled = root / "claude-2026-09.jsonl"
    pulled.write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n" + pulled_row("2026-09-14 09:01:00", "typed", "Two.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    labels = root / "sort" / "labels" / "chunk-001.tsv"
    labels.write_text("m00001\tdemo\tfact\tOne\nm00002\tdemo\tfact\tTwo\n", encoding="utf-8")
    assert "waiting for a label: 0" in run("words_todo.py", root, home).stdout
    # A later message arrives. Ids one and two stay where they were; only the third goes out.
    pulled.write_text(pulled.read_text(encoding="utf-8") + pulled_row("2026-09-15 08:00:00", "typed", "Three, the new one.") + "\n", encoding="utf-8")
    before = labels.read_text(encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    todo = run("words_todo.py", root, home)
    assert todo.returncode == 0 and "waiting for a label: 1" in todo.stdout
    pieces = list((root / "sort" / "todo").glob("todo-*.txt"))
    assert len(pieces) == 1
    text = pieces[0].read_text(encoding="utf-8")
    assert "### m00003" in text and "Three, the new one." in text and "m00001" not in text and "m00002" not in text
    assert labels.read_text(encoding="utf-8") == before


def test_an_older_message_arriving_late_stops_the_renumbering(tmp_path):
    home, root = folders(tmp_path, [])
    pulled = root / "claude-2026-09.jsonl"
    pulled.write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n" + pulled_row("2026-09-14 09:02:00", "typed", "Two.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    ids_before = (root / "sort" / "ids.jsonl").read_text(encoding="utf-8")
    # A message from between the two turns up in a later pull, under another chat. Id two would move to it.
    pulled.write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n" + pulled_row("2026-09-14 09:01:00", "typed", "Late.", "chat-9") + "\n"
                      + pulled_row("2026-09-14 09:02:00", "typed", "Two.") + "\n", encoding="utf-8")
    stopped = run("words_chunks.py", root, home)
    assert stopped.returncode != 0 and "nothing changed" in stopped.stderr
    assert (root / "sort" / "ids.jsonl").read_text(encoding="utf-8") == ids_before
    assert run("words_chunks.py", root, home, "--renumber").returncode == 0
    assert (root / "sort" / "ids.jsonl").read_text(encoding="utf-8") != ids_before


def test_messages_that_share_their_opening_are_still_told_apart(tmp_path):
    # Same chat, same second, the same first 300 characters, different endings.
    opening = "A" * 320
    said, job = opening + " keep the log append only.", opening + " you are a worker, write OUTPUT.md."
    home, root = folders(tmp_path, [claude_line(said, "human"), claude_line(job, "task-notification")])
    (root / "claude-2026-09.jsonl").write_text(pulled_row(WHEN, "typed", said) + "\n" + pulled_row(WHEN, "typed", job) + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    assert run("words_origin.py", root, home).returncode == 0
    assert "m00002" in not_owner(root) and "m00001" not in not_owner(root)


def test_a_late_message_in_the_same_chat_and_second_stops_the_renumbering(tmp_path):
    home, root = folders(tmp_path, [])
    pulled = root / "claude-2026-09.jsonl"
    pulled.write_text(pulled_row(WHEN, "typed", "The ruling.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    ids_before = (root / "sort" / "ids.jsonl").read_text(encoding="utf-8")
    # A second message from the same chat and second is pulled later and lands ahead of the first.
    pulled.write_text(pulled_row(WHEN, "typed", "A question, pulled late.") + "\n" + pulled_row(WHEN, "typed", "The ruling.") + "\n", encoding="utf-8")
    stopped = run("words_chunks.py", root, home)
    assert stopped.returncode != 0 and "nothing changed" in stopped.stderr
    assert (root / "sort" / "ids.jsonl").read_text(encoding="utf-8") == ids_before


def test_a_cut_off_label_line_leaves_its_message_waiting(tmp_path):
    home, root = folders(tmp_path, [])
    (root / "claude-2026-09.jsonl").write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tdemo\n", encoding="utf-8")
    assert "waiting for a label: 1" in run("words_todo.py", root, home).stdout
    assert run("words_journal.py", root, home).returncode != 0


def test_ids_with_no_fingerprint_stop_the_run_until_they_are_adopted(tmp_path):
    home, root = folders(tmp_path, [])
    pulled = root / "claude-2026-09.jsonl"
    pulled.write_text(pulled_row(WHEN, "typed", "The ruling.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    ids = root / "sort" / "ids.jsonl"
    old_style = [json.loads(line) for line in ids.read_text(encoding="utf-8").splitlines()]
    for row in old_style:
        del row["hash"]
    ids.write_text("\n".join(json.dumps(row) for row in old_style) + "\n", encoding="utf-8")
    before = ids.read_text(encoding="utf-8")
    stopped = run("words_chunks.py", root, home)
    assert stopped.returncode != 0 and "--adopt-ids" in stopped.stderr and ids.read_text(encoding="utf-8") == before
    assert run("words_chunks.py", root, home, "--adopt-ids").returncode == 0
    assert all("hash" in json.loads(line) for line in ids.read_text(encoding="utf-8").splitlines())
    assert run("words_chunks.py", root, home).returncode == 0


def test_the_pull_keeps_every_message_when_one_row_has_a_null_timestamp(tmp_path):
    rows = [claude_line("First.", "human"), claude_line("Second, with a null time.", "human"), claude_line("Third.", "human")]
    second = json.loads(rows[1])
    second["timestamp"] = None
    rows[1] = json.dumps(second, separators=(",", ":"))
    for n, line in enumerate(rows):  # the puller skips rows that repeat an id
        row = json.loads(line)
        row["uuid"] = f"u{n}"
        rows[n] = json.dumps(row, separators=(",", ":"))
    home, root = folders(tmp_path, rows)
    done = run("pull_words.py", root, home)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "FAILED" not in done.stdout
    texts = [json.loads(line)["text"] for f in root.glob("claude-*.jsonl") for line in f.read_text(encoding="utf-8").splitlines()]
    assert sorted(texts) == ["First.", "Second, with a null time.", "Third."]


def test_an_unreadable_store_fails_the_pull(tmp_path):
    home, root = folders(tmp_path, [claude_line("First.", "human")])
    (home / ".codex").mkdir()
    (home / ".codex" / "thread_history_1.sqlite").write_text("not a database", encoding="utf-8")
    done = run("pull_words.py", root, home)
    assert done.returncode != 0 and "codex FAILED" in done.stdout


def test_the_waiting_list_clears_its_own_earlier_pieces(tmp_path):
    home, root = folders(tmp_path, [])
    (root / "claude-2026-09.jsonl").write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    assert "waiting for a label: 1" in run("words_todo.py", root, home).stdout
    assert len(list((root / "sort" / "todo").glob("todo-*.txt"))) == 1
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tdemo\tfact\tOne\n", encoding="utf-8")
    assert "waiting for a label: 0" in run("words_todo.py", root, home).stdout
    assert list((root / "sort" / "todo").glob("todo-*.txt")) == []


def test_a_chat_file_that_cannot_be_opened_fails_the_pull_and_keeps_the_earlier_one(tmp_path):
    home, root = folders(tmp_path, [claude_line("First.", "human")])
    assert run("pull_words.py", root, home).returncode == 0
    earlier = {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")}
    assert earlier
    # A chat file that cannot be opened: a folder with a chat file's name stands in for a locked file.
    (home / ".claude" / "projects" / "p" / "locked.jsonl").mkdir()
    done = run("pull_words.py", root, home)
    assert done.returncode != 0 and "could not be opened" in done.stdout and "left as it was" in done.stdout
    assert {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")} == earlier


def test_check_names_the_label_line_that_could_not_be_read(tmp_path):
    home, root = folders(tmp_path, [])
    (root / "claude-2026-09.jsonl").write_text(pulled_row("2026-09-14 09:00:00", "typed", "One.") + "\n", encoding="utf-8")
    assert run("words_chunks.py", root, home).returncode == 0
    (root / "sort" / "labels" / "chunk-001.tsv").write_text("m00001\tdemo\n", encoding="utf-8")
    done = run("words_journal.py", root, home)
    assert done.returncode != 0 and "chunk-001.tsv line 1" in done.stderr
    assert "chunk-001.tsv line 1" in (root / "journal" / "CHECK.md").read_text(encoding="utf-8")


def test_an_unreadable_codex_thread_list_fails_the_pull_and_keeps_the_earlier_one(tmp_path):
    import sqlite3
    home, root = folders(tmp_path, [claude_line("First.", "human")])
    assert run("pull_words.py", root, home).returncode == 0
    earlier = {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")}
    codex = home / ".codex"
    codex.mkdir()
    con = sqlite3.connect(codex / "thread_history_1.sqlite")
    con.execute("create table thread_items (thread_id text, created_at_ms integer, item_type text, item_json text)")
    con.execute("insert into thread_items values ('t1', 1790000000000, 'userMessage', ?)",
                (json.dumps({"content": [{"type": "text", "text": "Typed in Codex."}]}),))
    con.commit()
    con.close()
    (codex / "state_5.sqlite").write_text("not a database", encoding="utf-8")
    done = run("pull_words.py", root, home)
    assert done.returncode != 0 and "thread list could not be read" in done.stdout
    assert {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")} == earlier


def test_a_bad_codex_voice_row_fails_the_pull_and_keeps_the_earlier_one(tmp_path):
    import sqlite3
    home, root = folders(tmp_path, [claude_line("First.", "human")])
    assert run("pull_words.py", root, home).returncode == 0
    earlier = {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")}
    codex = home / ".codex"
    codex.mkdir()
    con = sqlite3.connect(codex / "thread_history_1.sqlite")
    con.execute("create table thread_items (thread_id text, created_at_ms integer, item_type text, item_json text)")
    con.execute("create table thread_realtime_items (thread_id text, created_at_ms integer, item_type text, item_json text)")
    con.execute("insert into thread_realtime_items values ('t1', 1790000000000, 'userTranscript', 'not json')")
    con.execute("insert into thread_realtime_items values ('t1', 1790000001000, 'userTranscript', ?)", (json.dumps({"text": "Spoken."}),))
    con.commit()
    con.close()
    state = sqlite3.connect(codex / "state_5.sqlite")
    state.execute("create table threads (id text, cwd text, title text, thread_source text, originator text)")
    state.commit()
    state.close()
    done = run("pull_words.py", root, home)
    assert done.returncode != 0 and "voice row(s) could not be read" in done.stdout
    assert {f.name: f.read_text(encoding="utf-8") for f in root.glob("*.jsonl")} == earlier
