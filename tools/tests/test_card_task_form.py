"""The one card form: what a card must say, and how it is compared with the launch and the return."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/card_check.py"
spec = importlib.util.spec_from_file_location("card_check", TOOL)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

GOOD = '''# Canon task: accept a dropped folder

Scope: Desktop drop handler and its test. Other audit findings stay with their owners.
Builder: Sol
Reviewer: Opus
Deliver to: work/drop-folder
Base: 0123456789abcdef0123456789abcdef01234567
Owned files: ["src/drop.py", "tests/test_drop.py"]
Forbidden files: ["src/release"]
Sources: src/drop.py and the owner's walkthrough.

Owner words (2026-12-04): "Let me drop a whole folder on intake."

## Done when
1. [test] Intake accepts a dropped folder. Run the drop test and check both filenames are queued.
2. [app_walk] The queue shows both files. Drop a folder with a PDF and a TIFF on deed intake.
'''


def numbers(text):
    return {number for number, _ in checker.check_card(text, form="auto", paths=False)[0]}


def messages(text):
    return " | ".join(message for _, message in checker.check_card(text, form="auto", paths=False)[0])


def test_good_card_passes_and_is_read_as_the_one_form():
    failures, _, form = checker.check_card(GOOD, form="auto", paths=False)
    assert form == "task" and failures == []


def test_old_forms_are_still_told_apart():
    assert checker.detect_form("# CARD: old lane (2026-11-02)\n") == "opus"
    assert checker.detect_form("Runs on: Codex (reason)\nDONE WHEN: x\n") == "codex"


@pytest.mark.parametrize("without", [
    'Owner words (2026-12-04): "Let me drop a whole folder on intake."\n',
    "(2026-12-04)",
    '"Let me drop a whole folder on intake."',
])
def test_his_dated_words_are_required(without):
    text = GOOD.replace(without, "")
    assert 2 in numbers(text)
    assert "A card without them is refused" in messages(text)


def test_same_fingerprint_as_the_completion_check(tmp_path):
    card = tmp_path / "CARD.md"
    card.write_text(GOOD, encoding="utf-8")
    ours = subprocess.run([sys.executable, "-B", str(TOOL), str(card), "--form", "auto"],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)
    theirs = subprocess.run([sys.executable, "-B", str(ROOT / "tools/check_task.py"), str(card)],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert ours.returncode == 0 and theirs.returncode == 0, ours.stdout + theirs.stdout + theirs.stderr
    assert "PASS" in ours.stdout.splitlines()
    assert f"FINGERPRINT: {theirs.stdout.strip()}" in ours.stdout.splitlines()


@pytest.mark.parametrize("old,new", [
    ("Builder: Sol", "Builder: inherit"),
    ("Builder: Sol", "Builder: default"),
    ("Builder: Sol", "Builder: the desk's"),
    ("Builder: Sol", "Builder: Sol (gpt-6.2-sol), in the drop worktree"),
    ("Builder: Sol", "Builder: Opus"),
    ("Builder: Sol", "Builder: claude-opus-5-5"),
    ("Reviewer: Opus", "Reviewer: Opus, claude-opus-5-5"),
    ("Reviewer: Opus", "Reviewer: same"),
    ("Reviewer: Opus", "Reviewer: ,"),
    ("Reviewer: Opus", "Reviewer: , ,"),
    ("Reviewer: Opus", "Reviewer: Opus\nCoordinator: Astra"),
])
def test_builder_and_reviewer_are_named_and_different(old, new):
    assert 1 in numbers(GOOD.replace(old, new))


def test_a_named_coordinator_other_than_astra_is_allowed():
    assert numbers(GOOD.replace("Reviewer: Opus", "Reviewer: Opus\nCoordinator: Opus")) == set()


@pytest.mark.parametrize("old,new", [
    ("Base: 0123456789abcdef0123456789abcdef01234567\n", ""),
    ("Base: 0123456789abcdef0123456789abcdef01234567", "Base: 0123456"),
    ('Forbidden files: ["src/release"]\n', ""),
    ("Deliver to: work/drop-folder", "Deliver to: local commits on work/drop-folder, nothing pushed"),
    ("Deliver to: work/drop-folder", "Deliver to: main"),
    ("Deliver to: work/drop-folder", "Deliver to: work//drop-folder"),
    ("Deliver to: work/drop-folder", "Deliver to: work/drop-folder.lock"),
    ("Deliver to: work/drop-folder", "Deliver to: work/drop..folder"),
    ("Deliver to: work/drop-folder", "Deliver to: release/sunday-clean-v1"),
    ('Owned files: ["src/drop.py", "tests/test_drop.py"]\n', ""),
    ('"src/drop.py"', '"src/*.py"'),
    ('"src/drop.py"', '"src\\\\drop.py"'),
    ('"src/drop.py"', '"src/release/drop.py"'),
    ('Owned files: ["src/drop.py", "tests/test_drop.py"]', "Owned files: src/drop.py"),
])
def test_owned_files_need_base_branch_and_exact_paths(old, new):
    assert 5 in numbers(GOOD.replace(old, new))


def test_a_job_that_changes_no_files_needs_no_base():
    text = GOOD.replace('Owned files: ["src/drop.py", "tests/test_drop.py"]', "Owned files: []")
    text = text.replace("Base: 0123456789abcdef0123456789abcdef01234567\n", "").replace('Forbidden files: ["src/release"]\n', "")
    assert numbers(text.replace("Deliver to: work/drop-folder", "Deliver to: a written answer in the handoff folder")) == set()


def test_every_outcome_says_how_it_is_proved():
    text = GOOD.replace("2. [app_walk] The queue", "2. The queue")
    assert 6 in numbers(text) and "Outcome 2 must start with how it is proved" in messages(text)


def test_sources_and_plain_dashes_are_required():
    assert 4 in numbers(GOOD.replace("Sources: src/drop.py and the owner's walkthrough.\n", ""))
    assert numbers(GOOD.replace("Sources: src/drop.py and the owner's walkthrough.", "## Sources\n\n- src/drop.py")) == set()
    assert 12 in numbers(GOOD.replace("folder. Run", "folder \u2014 run"))


def card_fixes(text):
    """Each failure of a card, with the fix line printed after it."""
    return [(number, message, checker.fix_for(message))
            for number, message in checker.check_card(text, form="auto", paths=False)[0]]


@pytest.mark.parametrize("old,new,number,fix", [
    ("Deliver to: work/drop-folder", "Deliver to: main", 5, "Name a work branch on Deliver to:"),
    ("2. [app_walk] The queue", "   a wrapped note\n2. [app_walk] The queue", 6, "Under ## Done when write only numbered lines"),
    ("2. [app_walk] The queue", "1. [app_walk] The queue", 6, "Outcome number 1 is used twice"),
    ('Owner words (2026-12-04): "Let me drop a whole folder on intake."\n', "", 2, "Add a line above ## Done when: Owner words (YYYY-MM-DD)"),
    ("Sources: src/drop.py and the owner's walkthrough.\n", "", 4, "Add a Sources: line"),
    ('Owned files: ["src/drop.py", "tests/test_drop.py"]\n', "", 5, "Add Owned files:"),
    ("Base: 0123456789abcdef0123456789abcdef01234567", "Base: 0123456", 5, "Write Base: with the full 40-character id"),
    ("Deliver to: work/drop-folder\n", "", 6, "Write Deliver to: exactly once above ## Done when"),
    ("Deliver to: work/drop-folder", "Deliver to: work/drop-folder\nDeliver to: work/other", 6, "Write Deliver to: exactly once"),
])
def test_each_shape_refusal_says_its_own_fix(old, new, number, fix):
    found = [(n, f) for n, _, f in card_fixes(GOOD.replace(old, new)) if n == number]
    assert any(f and f.startswith(fix) for _, f in found), found


def test_the_example_in_the_how_to_passes():
    blocks = re.findall(r"```markdown\n(.*?)```", (ROOT / "docs/CARDS.md").read_text(encoding="utf-8"), re.S)
    assert blocks, "docs/CARDS.md needs its example card"
    failures, _, form = checker.check_card(blocks[0], form="auto", paths=False)
    assert form == "task" and failures == []


# --- the card against a real checkout ---------------------------------------------------------

def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout.strip()


@pytest.fixture
def job(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src/release").mkdir(parents=True)
    (repo / "tests").mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, capture_output=True, stdin=subprocess.DEVNULL)
    (repo / "src/drop.py").write_text("old\n", encoding="utf-8")
    (repo / "src/other.py").write_text("old\n", encoding="utf-8")
    (repo / "src/release/notes.txt").write_text("old\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "work/drop-folder")
    text = GOOD.replace("0123456789abcdef0123456789abcdef01234567", base)
    fields = checker.check_task_form(text)[1]
    return repo, text, fields


def started(job, model="gpt-6.2-sol", read_only=False):
    repo, _, fields = job
    return checker.start_problems(fields, repo, model, read_only)


def test_a_build_starts_only_on_the_cards_model_branch_and_base(job):
    repo, _, fields = job
    problems, snapshot = started(job)
    assert problems == [] and snapshot["git"]["branch"] == "work/drop-folder"
    assert started(job, "Sol")[0] == []
    assert "is not the card's builder" in started(job, "claude-opus-5-5")[0][0]
    assert "Name the model" in started(job, "")[0][0]
    assert started(job, "claude-opus-5-5", read_only=True)[0] == []
    assert "is not the card's reviewer" in started(job, "gpt-6.2-sol", read_only=True)[0][0]


def test_a_build_does_not_start_on_the_wrong_branch_or_a_moved_or_dirty_checkout(job):
    repo, _, fields = job
    git(repo, "checkout", "-q", "main")
    assert any("the card delivers to work/drop-folder" in p for p in started(job)[0])
    git(repo, "checkout", "-q", "work/drop-folder")
    (repo / "src/drop.py").write_text("stray\n", encoding="utf-8")
    assert any("not clean before the build: src/drop.py" in p for p in started(job)[0])
    git(repo, "commit", "-q", "-am", "someone else's commit")
    assert any("the card's Base is" in p for p in started(job)[0])


def start_fix(job, problem_text, **launch):
    repo, _, fields = job
    problems = started(job, **launch)[0]
    chosen = [p for p in problems if problem_text in p]
    assert chosen, problems
    return checker.fix_for(chosen[0], fields)


def test_each_launch_refusal_says_its_own_fix(job):
    repo, _, fields = job
    assert start_fix(job, "is not the card's builder", model="claude-opus-5-5").startswith("Pass -Model with the card's builder")
    assert start_fix(job, "Name the model", model="").startswith("Pass -Model with the card's builder")
    git(repo, "checkout", "-q", "main")
    branch = start_fix(job, "the card delivers to")
    assert "use its existing worktree" in branch and f"git worktree add -b work/drop-folder <folder> {fields['base']}" in branch
    git(repo, "checkout", "-q", "work/drop-folder")
    (repo / "src/drop.py").write_text("stray\n", encoding="utf-8")
    assert start_fix(job, "not clean") == "Commit or remove src/drop.py in the worktree before the launch. Never reset."
    git(repo, "commit", "-q", "-am", "someone else's commit")
    base = start_fix(job, "the card's Base is")
    # The branch may already exist, so the fix never only says to make it again.
    assert base.startswith("If work/drop-folder already has a worktree, use it")
    assert f"otherwise cut a clean worktree at the card's Base: git worktree add -b work/drop-folder <folder> {fields['base']}" in base
    assert "Correct the card's Base only after confirming which commit was intended." in base
    assert "rev-parse" not in base


def test_a_wrong_base_prints_fail_then_fix_with_the_same_exit_code(job, tmp_path):
    repo, text, _ = job
    card = tmp_path / "CARD.md"
    card.write_text(text, encoding="utf-8")
    git(repo, "commit", "-q", "--allow-empty", "-m", "moved")
    result = subprocess.run([sys.executable, "-B", str(TOOL), str(card), "--start", str(repo), "--model=gpt-6.2-sol"],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    lines = result.stdout.splitlines()
    assert result.returncode == 1 and lines[0] == "FORM: task", result.stdout
    at = next(i for i, line in enumerate(lines) if line.startswith("FAIL 13: The checkout is at "))
    assert lines[at + 1].startswith("FIX: If work/drop-folder already has a worktree, use it")
    assert "PASS" not in lines


def test_a_one_form_card_is_read_as_the_task_form_without_the_flag(tmp_path):
    card = tmp_path / "CARD.md"
    card.write_text(GOOD, encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", str(TOOL), str(card)],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stdout
    assert result.stdout.splitlines()[:2] == ["FORM: task", "PASS"]


def test_an_unreadable_card_says_its_fix(tmp_path):
    result = subprocess.run([sys.executable, "-B", str(TOOL), str(tmp_path / "missing.md")],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    lines = result.stdout.splitlines()
    assert result.returncode == 1 and lines[0].startswith("FAIL 0: Cannot read card: ")
    assert lines[1] == "FIX: Check the card path: the file must exist and be saved as UTF-8."


def finish(job, snapshot, **more):
    repo, _, fields = job
    return checker.finish_problems(fields, repo, snapshot, **more)[0]


def test_an_in_scope_delivery_passes_and_everything_else_is_named(job):
    repo, _, fields = job
    _, snapshot = started(job)
    (repo / "src/drop.py").write_text("new\n", encoding="utf-8")
    (repo / "tests/test_drop.py").write_text("new\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "owned work")
    assert finish(job, snapshot) == []
    (repo / "src/other.py").write_text("new\n", encoding="utf-8")
    assert finish(job, snapshot) == ["Uncommitted: path src/other.py is outside assigned ownership."]
    git(repo, "commit", "-q", "-am", "outside")
    assert "Delivery: path src/other.py is outside assigned ownership." in finish(job, snapshot)
    git(repo, "revert", "--no-edit", "HEAD")
    assert "Delivery: path src/other.py is outside assigned ownership." in finish(job, snapshot), "a revert does not hide it"
    (repo / "src/release/notes.txt").write_text("new\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "forbidden")
    assert "Delivery: forbidden path src/release/notes.txt." in finish(job, snapshot)


def test_uncommitted_owned_work_keeps_the_job_open(job):
    repo, _, fields = job
    _, snapshot = started(job)
    (repo / "src/drop.py").write_text("new\n", encoding="utf-8")
    assert finish(job, snapshot) == ["Uncommitted: owned path src/drop.py is not committed (M)."]


def test_a_branch_switch_or_a_commit_on_another_branch_is_named(job):
    repo, _, fields = job
    _, snapshot = started(job)
    git(repo, "checkout", "-q", "main")
    (repo / "src/drop.py").write_text("on main\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "committed to main")
    stayed = checker.finish_problems(fields, repo, snapshot)
    assert any("the card delivers to work/drop-folder" in p for p in stayed[0])
    git(repo, "checkout", "-q", "work/drop-folder")
    problems, notes = checker.finish_problems(fields, repo, snapshot)
    assert any(p.startswith("The worker switched branches during the run: checkout:") for p in problems)
    assert notes == ["NOTE: branch main moved during the run. Confirm this worker did not move it."]


def test_a_delivery_off_the_base_is_refused(job):
    repo, text, fields = job
    other = dict(fields, base=git(repo, "commit-tree", "HEAD^{tree}", "-m", "unrelated"))
    assert any("does not descend from the card's Base" in p for p in checker.finish_problems(other, repo)[0])


def test_a_card_edited_after_launch_is_named(job):
    repo, text, fields = job
    _, snapshot = started(job)
    edited = checker.check_task_form(text.replace("both filenames are queued", "one filename is queued"))[1]
    assert "The card changed after the launch check." in checker.finish_problems(edited, repo, snapshot)[0]


def test_the_workers_own_unfinished_items_keep_the_job_open(job, tmp_path):
    repo, _, fields = job
    _, snapshot = started(job)
    last = tmp_path / "LAST.md"
    last.write_text("All done.\n", encoding="utf-8")
    assert any("no UNFINISHED_ITEMS: line" in p for p in finish(job, snapshot, last=last))
    last.write_text("Done.\nUNFINISHED_ITEMS: NONE\n", encoding="utf-8")
    assert finish(job, snapshot, last=last) == []
    last.write_text("Done.\nUNFINISHED_ITEMS:\n- item 2, the hard part, was skipped\n", encoding="utf-8")
    problems = finish(job, snapshot, last=last)
    assert len(problems) == 1 and "- item 2, the hard part, was skipped" in problems[0]
    assert finish(job, snapshot, last=tmp_path / "missing.md") != []


def test_a_read_only_review_that_changes_the_checkout_is_named(job):
    repo, _, fields = job
    _, snapshot = started(job, "claude-opus-5-5", read_only=True)
    assert checker.finish_problems(fields, repo, snapshot, read_only=True)[0] == []
    (repo / "src/drop.py").write_text("reviewer edit\n", encoding="utf-8")
    assert "A read-only review changed the checkout" in checker.finish_problems(fields, repo, snapshot, read_only=True)[0][0]


def test_the_command_line_carries_the_launch_state_from_start_to_finish(job, tmp_path):
    repo, text, _ = job
    card = tmp_path / "CARD.md"
    card.write_text(text, encoding="utf-8")
    snapshot = tmp_path / "launch.json"
    last = tmp_path / "LAST.md"
    last.write_text("UNFINISHED_ITEMS: NONE\n", encoding="utf-8")

    def run(*args):
        return subprocess.run([sys.executable, "-B", str(TOOL), str(card), "--form", "auto", *map(str, args)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    refused = run("--start", repo, "--model=claude-opus-5-5", "--snapshot", snapshot)
    assert refused.returncode == 1 and "FAIL 13: Launch model" in refused.stdout and not snapshot.exists()
    start = run("--start", repo, "--model=gpt-6.2-sol", "--snapshot", snapshot)
    assert start.returncode == 0 and "PASS" in start.stdout.splitlines(), start.stdout + start.stderr
    assert json.loads(snapshot.read_text(encoding="utf-8"))["git"]["branch"] == "work/drop-folder"
    (repo / "src/other.py").write_text("new\n", encoding="utf-8")
    end = run("--finish", repo, "--snapshot", snapshot, "--last", last)
    assert end.returncode == 1 and "OPEN: Uncommitted: path src/other.py is outside assigned ownership." in end.stdout
    assert "RETURN CHECK: open" in end.stdout
    git(repo, "checkout", "-q", "--", "src/other.py")
    assert run("--finish", repo, "--snapshot", snapshot, "--last", last).stdout.splitlines()[-1] == "RETURN CHECK: passed"
    assert run("--verify", repo).returncode == 0


def test_a_card_that_owns_no_files_must_leave_the_checkout_as_it_was(job):
    repo, text, _ = job
    none = checker.check_task_form(text.replace('Owned files: ["src/drop.py", "tests/test_drop.py"]', "Owned files: []"))[1]
    (repo / "notes.txt").write_text("there before the launch\n", encoding="utf-8")
    _, snapshot = checker.start_problems(none, repo, "gpt-6.2-sol", False)
    assert checker.finish_problems(none, repo, snapshot)[0] == []
    (repo / "src/other.py").write_text("new\n", encoding="utf-8")
    assert checker.finish_problems(none, repo, snapshot)[0] == ["The card owns no files, and the worker changed src/other.py (M)."]
    git(repo, "commit", "-q", "-am", "committed anyway")
    assert any("the checkout moved from" in p for p in checker.finish_problems(none, repo, snapshot)[0])


def test_a_card_edited_out_of_the_one_form_after_launch_stays_open(job, tmp_path):
    repo, text, _ = job
    card = tmp_path / "CARD.md"
    card.write_text(text, encoding="utf-8")
    snapshot = tmp_path / "launch.json"

    def run(*args):
        return subprocess.run([sys.executable, "-B", str(TOOL), str(card), "--form", "auto", *map(str, args)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    assert run("--start", repo, "--model=gpt-6.2-sol", "--snapshot", snapshot).returncode == 0
    missing = run("--finish", repo, "--snapshot", tmp_path / "deleted.json")
    assert missing.returncode == 1 and "The launch state could not be read" in missing.stdout
    card.write_text(text.replace("## Done when", "## Done When"), encoding="utf-8")
    end = run("--finish", repo, "--snapshot", snapshot)
    assert end.returncode == 1 and "The card changed after the launch check" in end.stdout and "RETURN CHECK: open" in end.stdout


def test_an_old_form_card_is_untouched_by_the_return_check(tmp_path):
    card = tmp_path / "CARD.md"
    card.write_text("Runs on: Codex (reason)\nOBJECTIVE: old.\n", encoding="utf-8")
    result = subprocess.run([sys.executable, "-B", str(TOOL), str(card), "--form", "auto", "--finish", str(tmp_path)],
                            capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert result.returncode == 0 and "not applicable to an old-form card" in result.stdout
