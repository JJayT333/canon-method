import importlib.util
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("card_check", ROOT / "tools/card_check.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

CARD = '''Runs on: Codex (reason)
OBJECTIVE: Work. Owner words (2026-11-01): "Do it".
STARTING STATE: A file exists.
SAVE AS YOU GO: Create C:\\work\\OUTPUT.md with STATUS: RUNNING.
READ FIRST: C:\\work\\input.md.
SCOPE: in: work; out: other work; do not touch: other files.
STEPS: 1. Work.
WHAT BAD LOOKS LIKE: do not guess (instead: check); BAD EXAMPLE: a guess.
DONE WHEN: output exists.
TIME LIMIT: 2 hours.
RETURN: VERIFIED, INFERRED, UNVERIFIED, NOT FOUND; MISSING FACTS.
'''


@pytest.mark.parametrize("number,old,new", [
    (1, "Runs on: Codex (reason)", "Runs on: Codex"),
    (2, 'Owner words (2026-11-01): "Do it"', "Owner words are missing"),
    (3, "STATUS: RUNNING", "running"),
    (4, "READ FIRST:", "READ LATER:"),
    (5, "SCOPE:", "Some text mentions SCOPE:"),
    (6, "DONE WHEN:", "DONE LATER:"),
    (7, "2 hours", "13 hours"),
    (8, "do not guess (instead: check)", "do not guess"),
    (9, "MISSING FACTS", "missing details"),
    (10, "STEPS:", "OTHER STEPS:"),
    (12, "output exists", "output\u2014exists"),
])
def test_failing_items(number, old, new):
    assert number in {n for n, _ in checker.check(CARD.replace(old, new))[0]}


def test_field_order_and_family_requirements():
    assert checker.check(CARD)[0] == []
    assert any("out of order" in msg for _, msg in checker.check(CARD.replace("STEPS: 1. Work.\n", "").replace("DONE WHEN:", "STEPS: 1. Work.\nDONE WHEN:"))[0])
    failures, _ = checker.check(CARD.replace("OBJECTIVE:", "Family: B\nOBJECTIVE:"))
    assert {4, 8, 10} <= {n for n, _ in failures}


def test_grok_withheld_and_quote():
    card = CARD.replace('Owner words (2026-11-01): "Do it"', "Owner words withheld (withheld-words rule)")
    assert checker.check(card, grok=True)[0] == []
    assert 2 in {n for n, _ in checker.check(CARD, grok=True)[0]}


def test_line_limit():
    assert 12 in {n for n, _ in checker.check(CARD + "\n" * 61)[0]}


# The Opus lane form (fire-opus-worker cards), a second accepted form. Synthetic cards only.
import unittest

OPUS_CARD = '''# CARD: a synthetic build lane (2026-01-02, fired 09:0x by the test desk)

Model: Claude Opus (claude-opus-test). This card names its model.

Owner words, verbatim: N1 09:01 "Build the thing."

## What this is
A build lane for a synthetic test.

## Where
- Output file (first minute, STATUS: RUNNING): record/landing/test/lane/OUTPUT.md.

## Commit
Small commits on the lane branch.

## Boundaries
No web. If something cannot run, end STATUS: FAILED.

## OUTPUT.md shape
Five plain lines, FINDINGS worst first, a verdict line.
'''


class OpusFormTest(unittest.TestCase):
    def fails(self, text, form="opus"):
        return checker.check_card(text, form=form, paths=False)[0]

    def numbers(self, text):
        return {n for n, _ in self.fails(text)}

    def test_synthetic_opus_card_passes(self):
        self.assertEqual(self.fails(OPUS_CARD), [])

    def test_auto_picks_form_by_line_one(self):
        self.assertEqual(checker.check_card(OPUS_CARD, form="auto")[2], "opus")
        self.assertEqual(checker.check_card(CARD, form="auto")[2], "codex")
        self.assertEqual(checker.check_card(OPUS_CARD, grok=True, form="auto")[2], "codex")

    def test_codex_default_unchanged(self):
        self.assertEqual(checker.check_card(CARD, paths=False)[:1], checker.check(CARD)[:1])
        self.assertIn(1, {n for n, _ in checker.check_card(OPUS_CARD, paths=False)[0]})

    def test_missing_model_line_fails(self):
        card = OPUS_CARD.replace("Model: Claude Opus (claude-opus-test). This card names its model.\n", "")
        self.assertTrue(any("Model:" in m for n, m in self.fails(card) if n == 1))

    def test_inherited_model_fails(self):
        card = OPUS_CARD.replace("Model: Claude Opus (claude-opus-test).", "Model: inherit the desk's.")
        self.assertIn(1, self.numbers(card))

    def test_missing_dated_quote_fails(self):
        card = OPUS_CARD.replace('N1 09:01 "Build the thing."', "the thing should be built.")
        self.assertTrue(any("quote" in m for n, m in self.fails(card) if n == 2))
        undated = OPUS_CARD.replace("N1 09:01 ", "N1 ")
        self.assertIn(2, self.numbers(undated))

    def test_missing_output_path_fails(self):
        card = OPUS_CARD.replace(": record/landing/test/lane/OUTPUT.md.", ": the output file.")
        self.assertNotEqual(card, OPUS_CARD)
        self.assertIn(3, self.numbers(card))
        self.assertIn(3, self.numbers(OPUS_CARD.replace("first minute, ", "")))

    def test_missing_sections_fail(self):
        self.assertIn(2, self.numbers(OPUS_CARD.replace("## What this is", "## About")))
        self.assertIn(5, self.numbers(OPUS_CARD.replace("## Boundaries", "## Limits")))
        self.assertIn(9, self.numbers(OPUS_CARD.replace("a verdict line", "a closing line")))
        self.assertIn(1, self.numbers(OPUS_CARD.replace("(2026-01-02, fired", "(fired")))

    def test_no_commit_line_counts(self):
        card = OPUS_CARD.replace("## Commit\nSmall commits on the lane branch.\n\n", "")
        self.assertIn(5, self.numbers(card))
        self.assertEqual(self.fails(card.replace("No web.", "No web, no commits.")), [])

    def test_dashes_and_length(self):
        self.assertIn(12, self.numbers(OPUS_CARD.replace("A build lane", "A build\u2014lane")))
        self.assertIn(12, self.numbers(OPUS_CARD + "\n" * 61))


@pytest.mark.parametrize("card,form", [(CARD, "codex"), (OPUS_CARD, "opus")])
def test_missing_path_blocks_both_forms(monkeypatch, card, form):
    monkeypatch.setattr(checker.os.path, "exists", lambda path: False)
    card += "\nRead C:\\missing\\source.txt\n"
    failures = checker.check_card(card, form=form)[0]
    assert (13, r"Path does not exist: C:\missing\source.txt") in failures
    assert not any(n == 13 for n, _ in checker.check_card(card, form=form, paths=False)[0])


def test_created_output_exempt_but_python_is_required(monkeypatch):
    monkeypatch.setattr(checker.os.path, "exists", lambda path: False)
    assert checker.preflight("SAVE AS YOU GO: Create C:\\new\\OUTPUT.md") == []
    assert checker.preflight("new worktree C:\\new\\tree; Python: C:\\missing\\python.exe") == [
        (13, r"Path does not exist: C:\missing\python.exe")]


def test_the_worker_creates_wording_passes_and_other_creates_wording_does_not(monkeypatch):
    monkeypatch.setattr(checker.os.path, "exists", lambda path: False)
    assert checker.preflight("Write C:\\new\\report.md; the worker creates it.") == []
    missing = [(13, r"Path does not exist: C:\inputs\index.csv")]
    assert checker.preflight("Read C:\\inputs\\index.csv created yesterday.") == missing
    assert checker.preflight("Read C:\\inputs\\index.csv (creates queue items).") == missing
    assert checker.preflight("Python: C:\\missing\\python.exe; the worker creates C:\\new\\out.md") == [
        (13, r"Path does not exist: C:\missing\python.exe")]


def test_a_missing_path_says_its_fix():
    assert checker.fix_for(r"Path does not exist: C:\inputs\index.csv") == (
        "Correct the path, or if the worker makes it, say on the same line that the worker creates it.")
    assert "python.exe path" in checker.fix_for(r"Path does not exist: C:\missing\python.exe")
    assert checker.fix_for("No path matches pattern: C:\\x\\no-*").startswith("Correct the pattern")


def test_a_missing_python_exe_in_any_case_says_it_must_exist(monkeypatch, capsys):
    monkeypatch.setattr(checker.os.path, "exists", lambda path: False)
    for name in ("PYTHON.EXE", "Python.Exe"):
        failures = checker.preflight(f"Python: C:\\missing\\{name}; the worker creates C:\\new\\out.md")
        assert failures == [(13, f"Path does not exist: C:\\missing\\{name}")]
        checker.print_fail(*failures[0])
        out = capsys.readouterr().out
        assert "It must exist even on a line that says the worker creates something." in out
        assert "say on the same line that the worker creates it" not in out


def test_a_listening_port_prints_its_fail_line_then_its_fix(monkeypatch, capsys, tmp_path):
    class Result:
        stdout = "  TCP    127.0.0.1:37391  0.0.0.0:0  LISTENING  4321\n"
    monkeypatch.setattr(checker.subprocess, "run", lambda *a, **kw: Result())
    # The port reading is unchanged: any wording but never, do not, don't or avoid still assigns the port.
    assert checker.preflight("No worker may use port 37391.") == [(13, "Port 37391 is in use by PID 4321")]
    assert checker.preflight("The demo holds port 37391; touch none.") == [(13, "Port 37391 is in use by PID 4321")]
    assert checker.preflight("Never use port 37391; the demo holds it.") == []
    card = tmp_path / "CARD.md"
    card.write_text(CARD + "Use port 37391.\n", encoding="utf-8")
    monkeypatch.setattr(checker.sys, "argv", ["card_check.py", str(card), "--no-paths"])
    assert checker.main() == 1
    lines = capsys.readouterr().out.splitlines()
    at = lines.index("FAIL 13: Port 37391 is in use by PID 4321")
    assert lines[at + 1] == ('FIX: If the card forbids port 37391, write "never port 37391" on its line; '
                             'if the card assigns it, pick a free port.')


def test_a_failure_with_no_known_fix_prints_no_fix_line(capsys):
    checker.print_fail(13, "Cannot check listening ports: no netstat")
    assert capsys.readouterr().out == "FAIL 13: Cannot check listening ports: no netstat\n"


def test_used_port_listener_reports_pid(monkeypatch):
    class Result:
        stdout = "  TCP    127.0.0.1:37391  0.0.0.0:0  LISTENING  4321\n  TCP  0.0.0.0:37380  0.0.0.0:0  LISTENING  9876\n"
    monkeypatch.setattr(checker.subprocess, "run", lambda *a, **kw: Result())
    failures = checker.preflight("Use port 37391 only; never ports 37380 to 37390.")
    assert failures == [(13, "Port 37391 is in use by PID 4321")]
    assert checker.preflight("Never use port 37380; use port 37391.") == failures


def test_real_listener_is_refused():
    with socket.socket() as listener:
        for port in range(55341, 55361):
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            pytest.fail("No test port available in 55341 to 55360")
        listener.listen()
        assert any(f"Port {port} is in use by PID " in message
                   for _, message in checker.preflight(f"Use port {port}."))


def test_tesseract_required(monkeypatch):
    monkeypatch.setattr(checker.shutil, "which", lambda name: None)
    monkeypatch.setattr(checker.os.path, "exists", lambda path: False)
    assert any("Tesseract binary not found" in message for _, message in checker.preflight("Use tesseract."))


def test_wildcard_path_passes_when_a_match_exists(tmp_path):
    (tmp_path / "canon-one").mkdir()
    assert checker.preflight(f"Read {tmp_path}\\canon-* first.") == []


def test_wildcard_path_fails_naming_the_pattern(tmp_path):
    failures = checker.preflight(f"Read {tmp_path}\\no-such-* first.")
    assert len(failures) == 1 and failures[0][0] == 13
    assert "no-such-*" in failures[0][1] and "Path does not exist" not in failures[0][1]


def test_preflight_with_stdin_closed_checks_ports(monkeypatch):
    seen = {}
    class Result:
        stdout = ""
    def fake_run(*a, **kw):
        seen.update(kw)
        return Result()
    monkeypatch.setattr(checker.subprocess, "run", fake_run)
    assert checker.preflight("Use port 37391.") == []
    assert seen.get("stdin") is checker.subprocess.DEVNULL


def test_preflight_runs_netstat_with_no_stdin(monkeypatch):
    monkeypatch.setattr(checker.sys, "stdin", None)
    messages = [m for _, m in checker.preflight("Use port 55399.")]
    assert not any("Cannot check listening ports" in m for m in messages)


@pytest.mark.parametrize("trigger", [
    r"Never touch the main checkout, then run pwsh -NoProfile -File shell\build.ps1 -Scratch.",
    r"Do not open the installed copy and run shell\build.ps1 -Scratch from the worktree.",
    r"Without touching the main copy (never the install folder), run pwsh -File shell\build.ps1 -Scratch -ScratchRoot C:\t\x.",
    r"Never run it without /D: run the installer with /S /D=C:\t\x\installed.",
    r"Never read shell\build.ps1.",
    "Do not run LAND-LOCR-Setup-0.0.9.exe.",
    "Never do the final check.",
])
def test_literal_gate_triggers_require_a_target_even_in_prohibitions(trigger):
    text = CARD.replace("Work. Owner words", trigger + " Owner words")
    assert checker.gate_command_mark(text)
    assert any("GATE TARGET:" in msg for _, msg in checker.check(text)[0])
    with pytest.raises(ValueError, match="GATE TARGET:"):
        checker.gate_request(text)
    text += "\nGATE TARGET: main at abcdef12\n"
    assert checker.gate_request(text)["required"]
    assert checker.check(text.replace("SCOPE:", "SCOPE: Run the landed gate. "))[0] == []


@pytest.mark.parametrize("mention", ["Installer switches: /S with /D=, does.", "Repair the approval button."])
def test_plain_fix_and_drive_switch_prose_are_ungated(mention):
    text = CARD.replace("Work. Owner words", mention + " Owner words")
    assert not checker.gate_request(text)["required"]
    assert checker.check(text)[0] == []


@pytest.mark.parametrize("trigger", ["shell\\build.ps1 -Scratch", "shell/build.ps1 -Scratch",
                                      "installer.exe /S /D=C:\\scratch",
                                      'installer.exe "/S" "/D=C:\\scratch"',
                                      "shell/build.ps1 -Scratch, never merge into main"])
def test_release_card_needs_gate_in_scope(trigger):
    text = CARD.replace("Work. Owner words", trigger + ". Owner words") + "\nGATE TARGET: main at abcdef12\n"
    assert (5, "Landing, build or final-check card must name landed_gate or the landed gate in SCOPE.") in checker.check(text)[0]
    assert checker.check(text.replace("SCOPE:", "SCOPE: Run the landed gate. "))[0] == []
    assert checker.check(text.replace("READ FIRST:", "READ FIRST: tools/landed_gate.py. "))[0]


def test_allow_merge_only_in_first_line_requires_scope_gate():
    text = CARD.replace("Runs on: Codex (reason)", "Runs on: Codex (reason), -AllowMerge")
    text += "\nGATE TARGET: main at 12345678\nLANDS: accepted at abcdef12\n"
    assert any(n == 5 and "landed_gate" in m for n, m in checker.check(text)[0])
    assert checker.check(text.replace("SCOPE:", "SCOPE: Run tools/landed_gate.py. "))[0] == []
    assert checker.check(CARD.replace("STEPS:", "STEPS: document -AllowMerge. "))[0] == []


def test_opus_release_card_needs_scope_gate_too():
    text = OPUS_CARD.replace("A build lane", "A shell/build.ps1 -Scratch lane") + "\nGATE TARGET: main at abcdef12\n"
    assert any(n == 5 and "landed_gate" in m for n, m in checker.check_opus(text)[0])
    assert checker.check_opus(text + "\n## Scope\nRun the landed gate.\n")[0] == []


def test_allow_merge_requires_target_and_lands():
    text = CARD.replace("(reason)", "(reason), -AllowMerge").replace("SCOPE:", "SCOPE: the landed gate.")
    target = "\nGATE TARGET: main at 12345678\n"
    lands = "\nLANDS: accepted at abcdef12, another at 87654321\n"
    assert any("GATE TARGET:" in msg for _, msg in checker.check(text + lands)[0])
    assert any("LANDS:" in msg for _, msg in checker.check(text + target)[0])
    assert checker.check(text + target + lands)[0] == []


@pytest.mark.parametrize("mention", [
    r"Read C:\work\app-installer\shell\node_modules.",
    "Never merge into main. Must not merge to main. No final installed check.",
    "Installer switches: /S with /D=, does.",
])
def test_ordinary_mentions_and_prohibitions_do_not_trigger(mention):
    assert checker.check(CARD.replace("Work. Owner words", mention + " Owner words"))[0] == []


def test_gate_target_alone_is_an_explicit_mark():
    assert checker.gate_request("GATE TARGET: main at abcdef12")["required"]
    assert checker.check(CARD + "\nGATE TARGET: main at abcdef12\n")[0]


