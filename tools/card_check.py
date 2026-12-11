"""Check the mechanically verifiable parts of a Canon worker card.

New cards use one form, the task form (docs/CARDS.md): Scope, Builder, Reviewer, Deliver to,
Owned files, the owner's dated words, Sources and numbered outcomes under ## Done when. It is the same
card tools/check_task.py reads at completion. --start and --finish compare the card with the
real launch and the real checkout.

Two older forms still check for old cards: the Codex form (Runs on:, then OBJECTIVE to RETURN)
and the Opus lane form (# CARD:, Model:, Owner words, verbatim:, ## sections). The form is read from
the card itself unless --form names one. A FAIL line with a known fix is followed by a FIX: line.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

FIELDS = ["OBJECTIVE", "STARTING STATE", "SAVE AS YOU GO", "READ FIRST",
          "READ AND SKIP", "SCOPE", "STEPS", "WHAT GOOD LOOKS LIKE",
          "WHAT BAD LOOKS LIKE", "DONE WHEN", "VERIFY", "TIME LIMIT", "RETURN"]
COMMON = {"OBJECTIVE", "SAVE AS YOU GO", "READ FIRST", "SCOPE", "DONE WHEN", "TIME LIMIT", "RETURN"}
EXTRA = {
    "A": {"STARTING STATE", "STEPS"},
    "B": {"STARTING STATE", "READ AND SKIP", "STEPS", "WHAT GOOD LOOKS LIKE", "WHAT BAD LOOKS LIKE", "VERIFY"},
    "C": {"STARTING STATE"},
    "D": {"READ AND SKIP", "STEPS", "WHAT GOOD LOOKS LIKE", "WHAT BAD LOOKS LIKE", "VERIFY"},
    "E": {"STARTING STATE", "READ AND SKIP", "STEPS", "WHAT GOOD LOOKS LIKE", "WHAT BAD LOOKS LIKE", "VERIFY"},
    "F": {"WHAT GOOD LOOKS LIKE", "WHAT BAD LOOKS LIKE"},
    "G": {"STARTING STATE", "READ AND SKIP", "STEPS", "VERIFY"},
}
NUM = {"OBJECTIVE": 2, "STARTING STATE": 10, "SAVE AS YOU GO": 3,
       "READ FIRST": 4, "READ AND SKIP": 4, "SCOPE": 5, "STEPS": 10,
       "WHAT GOOD LOOKS LIKE": 8, "WHAT BAD LOOKS LIKE": 8,
       "DONE WHEN": 6, "VERIFY": 10, "TIME LIMIT": 7, "RETURN": 9}


def gate_command_mark(text):
    """Literal text anywhere gates the card, including mentions and prohibitions."""
    return bool(re.search(
        r"shell[\\/]build\.ps1|Setup[-_ ]*v?\d+(?:\.\d+)*\.exe\b|/D=[A-Za-z]:|\bfinal\s+check\b",
        text, re.I))


def gate_request(text, allow_merge=False):
    """Read the gate marks once for both card validation and the launcher."""
    first_line = text.splitlines()[0] if text.splitlines() else ""
    allow_merge = allow_merge or bool(re.search(r"(?<!\S)-AllowMerge\b", first_line, re.I))
    release = gate_command_mark(text)
    target_lines = re.findall(r"^GATE TARGET:[ \t]*(.*)$", text, re.M | re.I)
    target = None
    if target_lines:
        match = re.fullmatch(r"([^\s,]+) at ([0-9a-fA-F]{4,40})", target_lines[0].strip())
        if len(target_lines) != 1 or not match:
            raise ValueError("GATE TARGET: needs one <branch> at <head> line.")
        target = match.group(2)
    if allow_merge and not target:
        raise ValueError("-AllowMerge needs GATE TARGET: <branch> at <head>.")
    if release and not target:
        raise ValueError("Gated card needs GATE TARGET: <branch> at <head>.")
    lands = []
    if allow_merge:
        land_lines = re.findall(r"^LANDS:[ \t]*(.*)$", text, re.M | re.I)
        if not land_lines:
            raise ValueError("-AllowMerge needs LANDS: <branch> at <head>.")
        for line in land_lines:
            for pair in line.strip().split(","):
                match = re.fullmatch(r"\s*([^\s,]+) at ([0-9a-fA-F]{4,40})\s*", pair)
                if not match:
                    raise ValueError("LANDS: needs <branch> at <head> pairs, separated by commas.")
                lands.append(match.group(2))
    return dict(required=bool(allow_merge or release or target_lines), target=target, lands=lands)


def landed_gate_scope_check(text, scope, allow_merge=False):
    """The landed gate adds a prerequisite without replacing any existing card checks."""
    try:
        request = gate_request(text, allow_merge)
    except ValueError as exc:
        return [(5, str(exc))]
    if request["required"] and not re.search(
            r"\blanded_gate\b|\bthe landed gate\b", scope, re.I):
        return [(5, "Landing, build or final-check card must name landed_gate or the landed gate in SCOPE.")]
    return []


def check(text, grok=False, allow_merge=False):
    lines = text.splitlines()
    failures = []
    def fail(number, message):
        failures.append((number, message))

    if not lines or not re.match(r"^Runs on:\s*\S.*\([^()]*\S[^()]*\)", lines[0]):
        fail(1, "Line one must start Runs on: and include a parenthesized reason.")
    family_lines = [line for line in lines if re.match(r"^Family:", line, re.I)]
    family = "A"
    if family_lines:
        match = re.match(r"^Family:\s*([A-G])(?:\b|$)", family_lines[0], re.I)
        if not match or len(family_lines) != 1:
            fail(10, "Family must be a single Family: A through G line.")
        else:
            family = match.group(1).upper()
    pattern = re.compile(r"^(" + "|".join(re.escape(f) for f in FIELDS) + r"):\s*(.*)$")
    found = {}
    current = None
    previous = -1
    for line_no, line in enumerate(lines, 1):
        m = pattern.match(line)
        if m:
            name, value = m.groups()
            index = FIELDS.index(name)
            if name in found:
                fail(NUM[name], f"Duplicate {name} field at line {line_no}.")
            elif index <= previous:
                fail(NUM[name], f"{name} is out of order at line {line_no}.")
            previous = max(previous, index)
            found[name] = [line_no, value]
            current = name
        elif current:
            found[current][1] += "\n" + line
    for field in FIELDS:
        if field in COMMON | EXTRA[family] and (field not in found or not found[field][1].strip()):
            fail(NUM[field], f"Missing or empty {field} field for family {family}.")
    def value(field):
        return found.get(field, [0, ""])[1]

    objective = value("OBJECTIVE")
    if objective:
        if grok:
            if "Owner words withheld (withheld-words rule)" not in objective:
                fail(2, "Grok objective must say Owner words withheld (withheld-words rule).")
            if re.search(r"Owner words\s*\([^)]*\)\s*:\s*[\"\u201c]", text, re.I) or re.search(r"journal(?: entry)?\s*:\s*[\"\u201c][^\"\u201d]+[\"\u201d]", text, re.I):
                fail(2, "Grok card appears to quote journal text.")
        elif not re.search(r'Owner words\s*\([^)]*\d{4}[-/]\d{1,2}[-/]\d{1,2}[^)]*\)\s*:\s*["\u201c][^"\u201d\n]+["\u201d]', objective):
            fail(2, "OBJECTIVE needs Owner words (date): followed by a quoted line.")
    save = value("SAVE AS YOU GO")
    if save and (not re.search(r'(?:[A-Za-z]:[\\/]|/|(?:[\w.-]+[\\/])+)[^\s,;]+', save) or 'STATUS: RUNNING' not in save):
        fail(3, "SAVE AS YOU GO needs an exact path and STATUS: RUNNING.")
    bad = value("WHAT BAD LOOKS LIKE")
    if bad:
        if not re.search(r'\bBAD EXAMPLE\b', bad, re.I):
            fail(8, "WHAT BAD LOOKS LIKE needs a labeled BAD EXAMPLE.")
        for part in re.split(r'[;\n]', bad):
            if re.search(r'\bdo not\b', part, re.I) and not re.search(r'\binstead\b', part, re.I):
                fail(8, "Each do not in WHAT BAD LOOKS LIKE needs an instead in the same clause.")
    time = value("TIME LIMIT")
    if time:
        match = re.search(r'\b(\d+(?:\.\d+)?)\s+hours?\b', time, re.I)
        if not match or not 0 < float(match.group(1)) <= 12:
            fail(7, "TIME LIMIT must name more than zero and at most 12 hours.")
    ret = value("RETURN")
    if ret and any(not re.search(r'\b' + label + r'\b', ret) for label in ("VERIFIED", "INFERRED", "UNVERIFIED", "NOT FOUND", "MISSING FACTS")):
        fail(9, "RETURN needs VERIFIED, INFERRED, UNVERIFIED, NOT FOUND and MISSING FACTS.")
    if '\u2014' in text or '\u2013' in text:
        fail(12, "Remove em-dashes and en-dashes.")
    if len(lines) > 60:
        fail(12, f"Card has {len(lines)} lines; maximum is 60.")
    failures.extend(landed_gate_scope_check(text, value("SCOPE"), allow_merge))
    return sorted(failures), found


OPUS_TITLE = re.compile(r"^# CARD:\s*\S.*\(\s*\d{4}-\d{2}-\d{2}\b[^()]*\)")
DATED_QUOTE = re.compile(r'(?:\d{4}-\d{2}-\d{2}|\b\d{1,2}:\d{2}\b)[^"\u201c\n]{0,40}["\u201c][^"\u201d\n]+["\u201d]')
CARD_PATH = re.compile(r'(?:[A-Za-z]:[\\/]|/|(?:[\w.-]+[\\/])+)[^\s,;]+')
NO_COMMIT = re.compile(r"\bno (?:git )?commits?\b|\bnever commits?\b|\bcommit nothing\b", re.I)


def is_task_form(text):
    return bool(re.search(r"^## Done when[ \t]*$", text, re.M) and re.search(r"^Builder:", text, re.M))


def detect_form(text, grok=False):
    """The task form has Builder: and ## Done when; the Opus lane form starts '# CARD:'; the rest is the Codex form."""
    if grok:
        return "codex"
    if is_task_form(text):
        return "task"
    return "opus" if text.startswith("# CARD:") else "codex"


OWNER_WORDS = re.compile(r'^Owner words\b[^\n"“]*\d{4}-\d{2}-\d{2}[^\n"“]*["“][^"”\n]{3,}["”]', re.M)
PROOF_TAG = re.compile(r"^\[(read|test|mounted_fixture|app_walk)\]\s+\S")
BRANCH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
PROTECTED_BRANCH = re.compile(r"(?:main|master|release(?:[/-].*)?)", re.I)


class _CardText:
    """Lets the completion check's own reader take card text that is already in memory."""
    def __init__(self, text):
        self._text = text

    def read_text(self, encoding=None):
        return self._text


_KEEP_OPEN = []


def _usable_stdin():
    """Give this process a valid input handle on Windows.

    The completion check's Git helper starts Git with this process's own input. A hidden launcher or a
    test runner can leave that handle invalid, and Git then cannot be started at all ("The handle is invalid").
    """
    if os.name != "nt" or _KEEP_OPEN:
        return
    import ctypes
    import msvcrt
    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    kernel.GetHandleInformation.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel.SetStdHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p]
    handle = kernel.GetStdHandle(ctypes.c_ulong(-10 & 0xFFFFFFFF))
    flags = ctypes.c_ulong()
    if handle and kernel.GetHandleInformation(handle, ctypes.byref(flags)):
        _KEEP_OPEN.append(None)
        return
    empty = open(os.devnull, "rb")
    _KEEP_OPEN.append(empty)
    kernel.SetStdHandle(ctypes.c_ulong(-10 & 0xFFFFFFFF), msvcrt.get_osfhandle(empty.fileno()))


def _siblings():
    folder = str(Path(__file__).resolve().parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    _usable_stdin()


def _valid_branch(name):
    """Git's own answer on whether this is a usable branch name."""
    try:
        return subprocess.run(["git", "check-ref-format", "--branch", name], capture_output=True,
                              stdin=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def task_fields(text):
    """Read the task form. Returns (failures, fields); fields holds what could be read."""
    _siblings()
    from check_task import read_brief
    from check_task_evidence import independence_key, qualification
    from check_task_git import paths, scope_problems
    from check_task_launcher import parse_json

    failures = []
    fields = dict(builder=None, reviewers=[], deliver=None, base=None, owned={}, forbidden={}, items={},
                  fingerprint=hashlib.sha256(text.encode("utf-8")).hexdigest())
    header = text.split("## Done when", 1)[0]

    def one(name):
        values = re.findall(rf"^{name}:[ \t]*(\S[^\r\n]*)$", header, re.M)
        if len(values) > 1:
            failures.append((1, f"State {name}: once above the numbered outcomes."))
        return values[0].strip() if len(values) == 1 else None

    try:
        fields["items"], fields["fingerprint"] = read_brief(_CardText(text))
    except ValueError as error:
        failures.append((6, str(error)))
    if not OWNER_WORDS.search(header):
        failures.append((2, 'Needs a line: Owner words (YYYY-MM-DD): "the exact words". A card without them is refused.'))
    if not re.search(r"^(?:Sources:[ \t]*\S|## Sources[ \t]*\n+[ \t]*\S)", header, re.M):
        failures.append((4, "Needs Sources: or a ## Sources section naming what the worker reads first."))
    for number, outcome in fields["items"].items():
        if not PROOF_TAG.match(outcome):
            failures.append((6, f"Outcome {number} must start with how it is proved: [read], [test], [mounted_fixture] or [app_walk]."))

    builder = one("Builder")
    if builder:
        try:
            fields["builder"] = qualification({"model": builder})[0]
        except ValueError:
            failures.append((1, f"Builder: must be one named model (Sol, Astra, Opus, Fable, Carbon or a full model id), not {builder!r}."))
    reviewer = one("Reviewer")
    for name in (reviewer or "").split(","):
        if not name.strip():
            continue
        try:
            fields["reviewers"].append(qualification({"model": name})[0])
        except ValueError:
            failures.append((1, f"Reviewer: each must be a named model, separated by commas, not {name.strip()!r}."))
    keys = [independence_key(name) for name in fields["reviewers"]]
    if reviewer is not None and not keys:
        failures.append((1, "Reviewer: names no model. A different model reviews every card."))
    if len(set(keys)) != len(keys):
        failures.append((1, "Reviewer: names the same model twice."))
    if fields["builder"] and independence_key(fields["builder"]) in keys:
        failures.append((1, "Builder and Reviewer resolve to the same model. A different model reviews."))
    coordinator = one("Coordinator")
    if coordinator and re.fullmatch(r"(?i)astra|gpt-6[.-]2-astra", coordinator.split()[0].strip(",.")):
        failures.append((1, "Coordinator: Astra never coordinates (rule 9). The owner names the coordinator."))

    owned_line = one("Owned files")
    forbidden_line = one("Forbidden files")
    for name, key, value in (("Owned files", "owned", owned_line), ("Forbidden files", "forbidden", forbidden_line)):
        if value is None:
            continue
        try:
            fields[key] = paths(parse_json(value))
        except ValueError as error:
            failures.append((5, f"{name}: needs a JSON list of exact repository paths with forward slashes. {error}"))
    if owned_line is None:
        failures.append((5, 'Needs Owned files: ["path", ...], the files the worker may change. Use [] for a job that changes none.'))
    fields["deliver"] = one("Deliver to")
    fields["base"] = one("Base")
    if fields["owned"]:
        if not fields["base"] or not re.fullmatch(r"[0-9a-f]{40}", fields["base"]):
            failures.append((5, "A card that owns files needs Base: with the full 40-character starting commit."))
        if forbidden_line is None:
            failures.append((5, "A card that owns files needs Forbidden files: [...]. Use [] when there are none."))
        deliver = fields["deliver"] or ""
        if not BRANCH_NAME.fullmatch(deliver) or not _valid_branch(deliver):
            failures.append((5, "A card that owns files needs Deliver to: with the bare local work branch name and nothing else."))
        elif PROTECTED_BRANCH.fullmatch(deliver):
            failures.append((5, f"Deliver to: {deliver} is a main or release branch. A worker delivers to a work branch."))
        try:
            failures.extend((5, problem) for problem in scope_problems(
                fields["owned"].values(), fields["owned"], fields["forbidden"], "Owned files"))
        except ValueError as error:
            failures.append((5, str(error)))
    return failures, fields


def check_task_form(text):
    """Check the one card form new cards use. Returns (failures, fields)."""
    failures, fields = task_fields(text)
    if '\u2014' in text or '\u2013' in text:
        failures.append((12, "Remove em-dashes and en-dashes."))
    return sorted(set(failures)), fields


def _git_state(cwd):
    """What the launch check remembers about a checkout, or None when cwd is not one."""
    _siblings()
    from check_task_git import changed_state, git, git_text
    if git(cwd, "rev-parse", "--is-inside-work-tree", allowed=(0, 128)).returncode:
        return None
    branch = git(cwd, "symbolic-ref", "--short", "-q", "HEAD", allowed=(0, 1)).stdout.decode().strip()
    refs = {}
    for line in git_text(cwd, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs/heads").splitlines():
        name, _, revision = line.rpartition(" ")
        if PROTECTED_BRANCH.fullmatch(name):
            refs[name] = revision
    reflog = git(cwd, "reflog", "show", "HEAD", "--format=%gs", allowed=(0, 128)).stdout.decode("utf-8", "replace").splitlines()
    return dict(head=git_text(cwd, "rev-parse", "--verify", "HEAD^{commit}"), branch=branch or None,
                status=sorted([path, status] for path, status in changed_state(cwd)),
                reflog=len(reflog), protected=refs)


def start_problems(fields, cwd, launch_model, read_only):
    """Compare the card with the launch about to happen. Returns (problems, snapshot)."""
    _siblings()
    from check_task_evidence import model
    problems = []
    role = "reviewer" if read_only else "builder"
    allowed = fields["reviewers"] if read_only else [fields["builder"]] if fields["builder"] else []
    named = model(launch_model)
    if not named:
        problems.append(f"Name the model for this launch. The card's {role} is {', '.join(allowed) or 'not readable'}.")
    elif named not in allowed:
        problems.append(f"Launch model {named} is not the card's {role} ({', '.join(allowed) or 'none named'}).")
    state = _git_state(cwd)
    if fields["owned"] and not read_only:
        if state is None:
            problems.append(f"The card owns files, and {cwd} is not a Git checkout.")
        else:
            if state["branch"] != fields["deliver"]:
                problems.append(f"The checkout is on {state['branch'] or 'no branch'}, and the card delivers to {fields['deliver']}.")
            if state["head"] != fields["base"]:
                problems.append(f"The checkout is at {state['head']}, and the card's Base is {fields['base']}.")
            problems.extend(f"The checkout is not clean before the build: {path} ({status.strip()})."
                            for path, status in state["status"])
    snapshot = dict(fingerprint=fields["fingerprint"], read_only=bool(read_only), git=state)
    return problems, snapshot


def finish_problems(fields, cwd, snapshot=None, read_only=False, last=None):
    """Compare the card with what the worker left. Returns (problems, notes)."""
    _siblings()
    from check_task_git import ancestor, changed_paths, changed_state, git, introduced_commits, scope_problems
    problems, notes = [], []
    before = (snapshot or {}).get("git")
    if snapshot and snapshot.get("fingerprint") != fields["fingerprint"]:
        problems.append("The card changed after the launch check.")
    state = _git_state(cwd)
    if read_only:
        if before and state and (state["head"], state["status"], state["reflog"]) != (
                before["head"], before["status"], before["reflog"]):
            problems.append(f"A read-only review changed the checkout {cwd}.")
    elif fields["owned"]:
        if state is None:
            problems.append(f"The card owns files, and {cwd} is not a Git checkout.")
        else:
            if state["branch"] != fields["deliver"]:
                problems.append(f"The checkout is on {state['branch'] or 'no branch'}, and the card delivers to {fields['deliver']}.")
            if before:
                moved = git(cwd, "reflog", "show", "HEAD", "--format=%gs", allowed=(0, 128)).stdout.decode(
                    "utf-8", "replace").splitlines()[:max(0, state["reflog"] - before["reflog"])]
                problems.extend(f"The worker switched branches during the run: {entry}"
                                for entry in moved if entry.startswith("checkout:"))
            try:
                if not ancestor(cwd, fields["base"], state["head"]):
                    problems.append(f"The delivery {state['head']} does not descend from the card's Base {fields['base']}.")
                else:
                    steps = [(fields["base"], state["head"]), *introduced_commits(cwd, fields["base"], state["head"])]
                    for older, newer in dict.fromkeys(steps):
                        problems.extend(scope_problems(changed_paths(cwd, older, newer),
                                                       fields["owned"], fields["forbidden"], "Delivery"))
                for path, status in changed_state(cwd):
                    scoped = list(scope_problems([path], fields["owned"], fields["forbidden"], "Uncommitted"))
                    problems.extend(scoped or [f"Uncommitted: owned path {path} is not committed ({status.strip()})."])
            except ValueError as error:
                problems.append(f"The checkout could not be compared with the card. {error}")
    elif before and state:
        # The card owns no files, so the checkout must be exactly as the launch found it.
        if state["head"] != before["head"]:
            problems.append(f"The card owns no files, and the checkout moved from {before['head']} to {state['head']}.")
        was = {path: status for path, status in before["status"]}
        problems.extend(f"The card owns no files, and the worker changed {path} ({status.strip()})."
                        for path, status in state["status"] if was.get(path) != status)
        problems.extend(f"The card owns no files, and the worker changed {path}."
                        for path in was if path not in {p for p, _ in state["status"]})
    if before and state:
        for name, revision in state["protected"].items():
            if before["protected"].get(name) != revision:
                notes.append(f"NOTE: branch {name} moved during the run. Confirm this worker did not move it.")
    if last is not None and not read_only:
        try:
            returned = Path(last).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            returned = ""
        footers = [i for i, line in enumerate(returned.splitlines()) if line.startswith("UNFINISHED_ITEMS:")]
        if not footers:
            problems.append("The worker's return has no UNFINISHED_ITEMS: line. The job stays open until it says what is unfinished.")
        else:
            rest = returned.splitlines()[footers[-1]:]
            first = rest[0][len("UNFINISHED_ITEMS:"):].strip()
            if first != "NONE" or any(line.strip() for line in rest[1:]):
                problems.append("The worker reported unfinished items, in its own words:\n" + "\n".join(rest))
    return list(dict.fromkeys(problems)), notes


def check_opus(text, allow_merge=False):
    """Check the Opus lane card form (fire-opus-worker): title, Model, Owner words, sections."""
    lines = text.splitlines()
    failures = []
    def fail(number, message):
        failures.append((number, message))

    if not lines or not OPUS_TITLE.match(lines[0]):
        fail(1, "Line one must be # CARD: <title> with a parenthesized YYYY-MM-DD date.")
    found = {}
    current = None
    for line_no, line in enumerate(lines, 1):
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            current = heading.group(1).strip()
            if current.lower() in {k.lower() for k in found}:
                current = None
            else:
                found[current] = [line_no, ""]
        elif current:
            found[current][1] += "\n" + line
    first_heading = next((n for n, line in enumerate(lines) if line.startswith("## ")), len(lines))
    models = [(n, line) for n, line in enumerate(lines[:first_heading], 1) if re.match(r"^Model:", line)]
    if len(models) != 1:
        fail(1, "The header (before the first ## heading) needs exactly one Model: line.")
    else:
        value = models[0][1][len("Model:"):].strip()
        if not re.search(r"[A-Za-z]", value) or re.match(r"(?i)(?:inherit|default|same\b|the desk'?s)", value):
            fail(1, "The Model: line must name the model; a lane never inherits the desk's.")
        else:
            found["MODEL"] = [models[0][0], value]
    words_at = next((n for n, line in enumerate(lines) if re.match(r"^Owner words, verbatim\b.*:", line)), None)
    if words_at is None:
        fail(2, "Needs a Owner words, verbatim: block.")
    else:
        block = [lines[words_at]]
        for line in lines[words_at + 1:]:
            if not line.strip() or line.startswith("#"):
                break
            block.append(line)
        if not DATED_QUOTE.search("\n".join(block)):
            fail(2, "Owner words, verbatim: needs at least one quote led by its date or clock time.")

    def section(prefix):
        return next((v for k, v in found.items() if k != "MODEL" and k.lower().startswith(prefix)), None)
    what = section("what this is")
    if not what or not what[1].strip():
        fail(2, "Missing or empty ## What this is section.")
    if not any(CARD_PATH.search(line) and re.search(r"\b[\w.-]+\.md\b", line)
               and re.search(r"\bfirst minute\b", line, re.I) and "STATUS: RUNNING" in line for line in lines):
        fail(3, "One line must name the output file path, first minute and STATUS: RUNNING.")
    bounds = section("boundaries")
    if not bounds or not bounds[1].strip():
        fail(5, "Missing or empty ## Boundaries section.")
    commit = section("commit")
    if not (commit and commit[1].strip()) and not NO_COMMIT.search(text):
        fail(5, "Needs a ## Commit section or a no-commit line.")
    shape = section("output.md shape") or section("done") or section("return")
    if not shape or not re.search(r"\bverdict\b|\bSTATUS\b", shape[1], re.I):
        fail(9, "Needs a ## OUTPUT.md shape (or Done when, Return) section naming the verdict or STATUS line.")
    if '\u2014' in text or '\u2013' in text:
        fail(12, "Remove em-dashes and en-dashes.")
    if len(lines) > 60:
        fail(12, f"Card has {len(lines)} lines; maximum is 60.")
    scope = section("scope")
    failures.extend(landed_gate_scope_check(text, scope[1] if scope else "", allow_merge))
    return sorted(failures), found


WINDOWS_PATH = re.compile(r'''(?i)\b[CJ]:[\\/][^\s,;"'()`]+''')
MAKES_PATH = re.compile(r"you make|new worktree|\bcreate\b|\bworker creates\b|made by|output file", re.I)
PORT_MENTION = re.compile(r"\bports?\s+(?:it\s+uses?\s+)?(\d{1,5}(?:\s*(?:,|and|to|-)\s*\d{1,5})*)", re.I)


def preflight(text, paths=True):
    """Check explicit prerequisites, without starting a lane or binding a port."""
    failures = []
    output_section = False
    ports = set()
    for line in text.splitlines():
        if re.match(r"^SAVE AS YOU GO:", line, re.I):
            output_section = True
        elif re.match(r"^(?:[A-Z][A-Z ]+:|##\s+)", line):
            output_section = bool(re.match(r"^##\s+SAVE AS YOU GO\b", line, re.I))
        if paths:
            for match in WINDOWS_PATH.finditer(line):
                path = match.group().rstrip(".:")
                exempt = output_section or bool(MAKES_PATH.search(line))
                if exempt and not path.lower().endswith("python.exe"):
                    continue
                if re.search(r"[*?]", path):
                    # A wildcard is not a path: it passes when any match exists.
                    if not glob.glob(path):
                        failures.append((13, f"No path matches pattern: {path}"))
                elif not os.path.exists(path):
                    failures.append((13, f"Path does not exist: {path}"))
        # A prohibition is not a request to use a port, but a later clause can be.
        for mention in PORT_MENTION.finditer(line):
            clause = re.split(r"[;.]", line[:mention.start()])[-1]
            if re.search(r"\b(?:never|do not|don't|avoid)\b", clause, re.I):
                continue
            parts = re.findall(r"\d{1,5}|\bto\b|-", mention.group(1), re.I)
            i = 0
            while i < len(parts):
                first = int(parts[i])
                if i + 2 < len(parts) and parts[i + 1].lower() in ("to", "-"):
                    last = int(parts[i + 2])
                    if 1 <= first <= last <= 65535:
                        ports.update(range(first, last + 1))
                    i += 3
                else:
                    if 1 <= first <= 65535:
                        ports.add(first)
                    i += 1
    if re.search(r"\btesseract\b", text, re.I) and not (shutil.which("tesseract") or os.path.exists(r"C:\Program Files\Tesseract-OCR\tesseract.exe")):
        failures.append((13, "Tesseract binary not found on PATH or at C:\\Program Files\\Tesseract-OCR\\tesseract.exe"))
    if ports:
        try:
            result = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, check=True,
                stdin=subprocess.DEVNULL)
            for line in result.stdout.splitlines():
                columns = line.split()
                if len(columns) >= 5 and columns[0].upper() == "TCP" and columns[3].upper() == "LISTENING":
                    match = re.search(r":(\d+)$", columns[1])
                    if match and int(match.group(1)) in ports:
                        failures.append((13, f"Port {match.group(1)} is in use by PID {columns[4]}"))
        except (OSError, subprocess.CalledProcessError) as exc:
            failures.append((13, f"Cannot check listening ports: {exc}"))
    return sorted(set(failures))


# Each refusal says how to write the card so it passes. A fix is chosen by the specific failure,
# never by a shared opening; a failure with no entry prints no FIX: line. docs/CARDS.md holds the rules.
FIXES = [
    (r"(?i)Path does not exist: .*python\.exe$",
     "Correct the python.exe path. It must exist even on a line that says the worker creates something."),
    (r"Path does not exist: ",
     "Correct the path, or if the worker makes it, say on the same line that the worker creates it."),
    (r"No path matches pattern: ",
     "Correct the pattern so it matches an existing path, or if the worker makes it, say on the same line that the worker creates it."),
    (r"Port (\d+) is in use by PID ",
     r'If the card forbids port \1, write "never port \1" on its line; if the card assigns it, pick a free port.'),
    (r"Tesseract binary not found",
     "Install Tesseract, or take the word tesseract off the card if the job does not use it."),
    (r"Expected one '## Done when' heading",
     "Write exactly one line ## Done when, after the header lines and before the numbered outcomes."),
    (r"State '(Scope|Builder|Reviewer|Deliver to)' once above",
     r"Write \1: exactly once above ## Done when. Scope, Builder, Reviewer and Deliver to are on every card; with Owned files: [] Deliver to names the record folder the result lands in."),
    (r"State ([A-Za-z ]+): once above",
     r"Keep one \1: line above ## Done when and delete the repeat."),
    (r"Choose a reviewer different from the builder",
     "Name a different model on Reviewer: than on Builder:."),
    (r"Expected a unique numbered outcome on this line: \s*(\d+(?:\.\d+)*)\. \S",
     r"Outcome number \1 is used twice. Renumber so each outcome has its own number."),
    (r"Expected a unique numbered outcome on this line: ",
     "Under ## Done when write only numbered lines (1. [test] outcome), one outcome per line. Move notes, bullets and wrapped text above ## Done when or onto the outcome's own line."),
    (r"The task has no numbered outcomes",
     "Add at least one numbered outcome under ## Done when, such as 1. [read] what is true when the job is done."),
    (r"Needs a line: Owner words",
     'Add a line above ## Done when: Owner words (YYYY-MM-DD): "the exact words", copied from what the owner typed.'),
    (r"Needs Sources: ",
     "Add a Sources: line above ## Done when naming what the worker reads first."),
    (r"Outcome (\S+) must start with how it is proved",
     r"Start outcome \1 with [read], [test], [mounted_fixture] or [app_walk] right after its number."),
    (r"Builder: must be one named model",
     "Write one model on Builder:, such as Opus or claude-opus-5-5, and nothing else on the line."),
    (r"Reviewer: each must be a named model|Reviewer: names no model",
     "Write one or more models on Reviewer:, separated by commas, such as Astra."),
    (r"Reviewer: names the same model twice",
     "Name each reviewer model once."),
    (r"Builder and Reviewer resolve to the same model",
     "Name a reviewer model different from the builder."),
    (r"Coordinator: Astra never coordinates",
     "Remove the Coordinator: line, or name the coordinator the owner named."),
    (r"(Owned|Forbidden) files: needs a JSON list",
     r'Write \1 files: as a JSON list of exact repository paths with forward slashes, such as ["tools/x.py"]: no backslash, wildcard, repeat or .git.'),
    (r"Needs Owned files: ",
     'Add Owned files: ["path", ...] with the files the worker may change, or Owned files: [] for a job that changes none.'),
    (r"A card that owns files needs Base: ",
     "Write Base: with the full 40-character id of the commit the work starts from."),
    (r"A card that owns files needs Forbidden files: ",
     "Add Forbidden files: [...], or Forbidden files: [] when there are none."),
    (r"A card that owns files needs Deliver to: ",
     "Write Deliver to: with only the local work branch name, such as work/topic-1210."),
    (r"Deliver to: \S+ is a main or release branch",
     "Name a work branch on Deliver to:, such as work/topic-1210. A worker never delivers to main or a release branch."),
    (r"Remove em-dashes and en-dashes",
     "Replace each em-dash and en-dash with a comma, a colon or a plain hyphen."),
    (r"Gated card needs GATE TARGET|GATE TARGET: needs one",
     "Add one line GATE TARGET: <branch> at <head>. The words final check, shell\\build.ps1, Setup-N.exe and /D=X: call the landed gate even inside a prohibition."),
    (r"Landing, build or final-check card must name landed_gate",
     "Name the landed gate in the card's scope."),
    (r"Name the model for this launch",
     "Pass -Model with the card's builder, or its reviewer with -ReadOnly."),
    (r"Launch model \S+ is not the card's",
     "Pass -Model with the card's builder (its reviewer with -ReadOnly), or correct Builder: or Reviewer: if the card is wrong."),
    (r"The card owns files, and .* is not a Git checkout",
     "Point -Cwd at the worktree for this card: git worktree add -b {deliver} <folder> {base}."),
    (r"The checkout is on .*, and the card delivers to ",
     "Launch in the worktree on {deliver}. If that branch already exists, use its existing worktree (git worktree list shows it); if not, cut one: git worktree add -b {deliver} <folder> {base}."),
    (r"The checkout is at \S+, and the card's Base is ",
     "If {deliver} already has a worktree, use it (git worktree list shows it); otherwise cut a clean worktree at the card's Base: git worktree add -b {deliver} <folder> {base}. Correct the card's Base only after confirming which commit was intended."),
    (r"The checkout is not clean before the build: (.+) \(",
     r"Commit or remove \1 in the worktree before the launch. Never reset."),
    (r"Cannot read card: ",
     "Check the card path: the file must exist and be saved as UTF-8."),
]


def fix_for(message, fields=None):
    """The one fix sentence for a failure message, or None."""
    for pattern, fix in FIXES:
        match = re.match(pattern, message)
        if match:
            # Only a fix that repeats part of the message is expanded, so a literal backslash stays one.
            text = match.expand(fix) if match.groups() else fix
            fields = fields or {}
            return (text.replace("{deliver}", fields.get("deliver") or "<Deliver to>")
                        .replace("{base}", fields.get("base") or "<Base>"))
    return None


def print_fail(number, message, fields=None):
    """Print a FAIL line, then its FIX: line when the failure has one."""
    print(f"FAIL {number}: {message}")
    fix = fix_for(message, fields)
    if fix:
        print(f"FIX: {fix}")


def check_card(text, grok=False, form="codex", paths=True, allow_merge=False):
    """Return (failures, found, form) for the named form; auto picks it from line one."""
    if form == "auto":
        form = detect_form(text, grok)
    if form == "task":
        failures, found = check_task_form(text)
    elif form == "opus":
        failures, found = check_opus(text, allow_merge)
    else:
        failures, found = check(text, grok, allow_merge)
    return (sorted(set(failures + preflight(text, paths=paths))), found, form)


def report_task(args, failures, fields):
    """Print the result for a task card: the card itself, then the launch or the return."""
    if args.finish or args.verify:
        # The return is judged against the card as written; a card that no longer parses is itself the finding.
        snapshot = None
        problems = [message for _, message in failures]
        if not problems and args.snapshot:
            try:
                snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                problems.append(f"The launch state could not be read: {exc}")
        if not problems:
            problems, notes = finish_problems(fields, args.finish or args.verify, snapshot,
                                              read_only=args.read_only, last=args.last)
            for note in notes:
                print(note)
        for problem in problems:
            print(f"OPEN: {problem}")
        print("RETURN CHECK: open" if problems else "RETURN CHECK: passed")
        return int(bool(problems))
    for number, message in failures:
        print_fail(number, message, fields)
    if not failures and args.start:
        problems, snapshot = start_problems(fields, args.start, args.model, args.read_only)
        for problem in problems:
            print_fail(13, problem, fields)
        failures = [(13, problem) for problem in problems]
        if not failures and args.snapshot:
            args.snapshot.write_text(json.dumps(snapshot, indent=1), encoding="utf-8")
    if not failures:
        print("PASS")
        print(f"FINGERPRINT: {fields['fingerprint']}")
    print("READ: compare each quote with what the owner typed, and each outcome with those words. The script cannot.")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("card", type=Path)
    parser.add_argument("--grok", action="store_true")
    parser.add_argument("--allow-merge", action="store_true")
    parser.add_argument("--gate-request", action="store_true", help="print gate marks as JSON, without preflight")
    parser.add_argument("--no-paths", action="store_true", help="skip path existence checks for a dead lane's record")
    parser.add_argument("--form", choices=["codex", "opus", "task", "auto"], default="auto",
                        help="auto (the default: read it from the card), task (the one form for new cards), codex or opus (old cards)")
    parser.add_argument("--start", type=Path, metavar="CHECKOUT",
                        help="also compare a task card with the launch about to happen in this folder")
    parser.add_argument("--finish", type=Path, metavar="CHECKOUT",
                        help="compare a task card with what the worker left in this folder")
    parser.add_argument("--verify", type=Path, metavar="CHECKOUT",
                        help="by hand: compare a task card's branch, Base and file lists with this checkout")
    parser.add_argument("--model", default="", help="the model this launch will use (with --start)")
    parser.add_argument("--read-only", action="store_true", help="the launch is a read-only review")
    parser.add_argument("--snapshot", type=Path, help="where --start saves, and --finish reads, the launch state")
    parser.add_argument("--last", type=Path, help="the worker's final message (with --finish)")
    args = parser.parse_args()
    if args.grok and args.form in ("opus", "task"):
        parser.error("--grok cards use the Codex form")
    if sum(bool(mode) for mode in (args.start, args.finish, args.verify)) > 1:
        parser.error("Choose one of --start, --finish and --verify.")
    try:
        text = args.card.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        print_fail(0, f"Cannot read card: {exc}")
        return 1
    if args.gate_request:
        try:
            print(json.dumps(gate_request(text, args.allow_merge)))
            return 0
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    failures, found, form = check_card(text, args.grok, args.form, paths=not args.no_paths,
                                     allow_merge=args.allow_merge)
    print(f"FORM: {form}")
    if form == "task":
        return report_task(args, failures, found)
    if args.finish or args.verify:
        if args.snapshot and args.snapshot.exists():
            # Only a one-form card leaves a launch state. If it no longer reads as one, it was edited after launch.
            print("OPEN: The card changed after the launch check and no longer reads as the one form.")
            print("RETURN CHECK: open")
            return 1
        print("RETURN CHECK: not applicable to an old-form card.")
        return 0
    for number, message in failures:
        print_fail(number, message)
    if not failures:
        print("PASS")
    print("MANUAL VERIFY/RETURN: ACCEPTED, HOUSEKEEPING OPEN is a recognized verdict when appropriate.")
    if form == "opus":
        print("MANUAL 6: Read the work, Checks and Walk sections for checkability.")
        print("MANUAL 11: Read the whole card for added scope and unsupported claims.")
        print("MANUAL 10: Read the work section for requirements a script cannot judge.")
        return int(bool(failures))
    print(f"MANUAL 6: Read DONE WHEN at line {found.get('DONE WHEN', ['missing'])[0]} for checkability.")
    print("MANUAL 11: Read the whole card for added scope and unsupported claims.")
    if args.grok:
        print("MANUAL 2: Read the whole Grok card for quoted journal text.")
    print("MANUAL 10: Read the family job block for requirements a script cannot judge.")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
