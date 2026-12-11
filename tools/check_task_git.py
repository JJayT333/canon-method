"""Read-only Git, path, and waiver checks for the local pilot."""

import hashlib
import json
import re
import subprocess
import unicodedata
from pathlib import Path, PureWindowsPath


COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
WAIVER_NAMES = {
    "line-ceiling-waivers.json", "python-shell-waivers.json",
    "storage-boundary-allowlist.json", "knip-named-exceptions.json",
}


def git(repo, *args, allowed=(0,)):
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-C", str(repo), *args],
        capture_output=True,
    )
    if result.returncode not in allowed:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed.")
    return result


def git_text(repo, *args):
    return git(repo, *args).stdout.decode("utf-8", "surrogateescape").strip()


def commit(repo, revision):
    if not isinstance(revision, str) or not COMMIT.fullmatch(revision):
        raise ValueError(f"Expected a full Git commit, received {revision!r}.")
    result = git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}", allowed=(0, 128))
    if result.stdout.decode().strip() != revision:
        raise ValueError(f"Commit {revision} is unavailable.")
    return revision


def ancestor(repo, revision, tip):
    return git(repo, "merge-base", "--is-ancestor", revision, tip, allowed=(0, 1)).returncode == 0


def branch_ref(repo, name):
    if not isinstance(name, str) or not name or name.startswith("-") or (
        name.startswith("refs/") and not name.startswith("refs/heads/")
    ):
        raise ValueError(f"Expected a local branch name, received {name!r}.")
    ref = name if name.startswith("refs/heads/") else f"refs/heads/{name}"
    if git(repo, "check-ref-format", ref, allowed=(0, 1)).returncode:
        raise ValueError(f"Invalid local branch {name!r}.")
    return ref


def branch_tip(repo, ref):
    result = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}", allowed=(0, 128))
    return result.stdout.decode().strip() if result.returncode == 0 else None


def path_key(path):
    if not isinstance(path, str):
        raise ValueError(f"Expected an exact repository-relative path, received {path!r}.")
    parts = path.split("/")
    if any(not p or p in {".", ".."} or p.casefold() == ".git"
           or p.endswith((" ", ".")) or RESERVED.match(p)
           for p in parts) or re.search(r'[\x00-\x1f\\:*?\[\]{}<>|"]', path):
        raise ValueError(f"Expected an exact repository-relative file (no globs): {path!r}.")
    return unicodedata.normalize("NFC", path).casefold()


def paths(values):
    if not isinstance(values, list):
        raise ValueError("Expected a list of exact paths.")
    result = {}
    for path in values:
        key = path_key(path)
        if key in result:
            raise ValueError(f"Repeated scoped path {path}.")
        result[key] = path
    return result


def has_file(repo, revision, path):
    result = git(repo, "cat-file", "-t", f"{revision}:{path}", allowed=(0, 128))
    return result.stdout.strip() == b"blob"


def changed_paths(repo, base, tip):
    # The two names of every rename must be in scope. A rename Git detects
    # as deletion plus addition is subject to exactly the same scope check.
    fields = iter(git(repo, "diff", "--no-ext-diff", "--name-status", "-z", "-M",
                      base, tip, "--").stdout.decode("utf-8", "surrogateescape").split("\0"))
    for status in fields:
        if status:
            yield next(fields)
            if status.startswith(("R", "C")):
                yield next(fields)


def introduced_commits(repo, base, tip):
    for line in git_text(repo, "rev-list", "--parents", f"{base}..{tip}").splitlines():
        revision, *parents = line.split()
        if parents:
            yield parents[0], revision
        else:
            raise ValueError(f"Commit {revision} has no available parent within the pinned history.")


def scope_problems(changes, owned, forbidden, label):
    for path in dict.fromkeys(changes):
        key = path_key(path)
        if key in forbidden or any(key.startswith(rule + "/") for rule in forbidden):
            yield f"{label}: forbidden path {path}."
        elif key not in owned:
            yield f"{label}: path {path} is outside assigned ownership."


def changed_state(repo, watched=()):
    options = ("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none")
    raw = git(repo, *options).stdout
    if watched:
        raw += b"".join(
            entry + b"\0" for entry in git(repo, "--literal-pathspecs", *options, "--ignored=matching", "--",
                                          *watched).stdout.split(b"\0") if entry.startswith(b"!! ")
        )
    fields = iter(raw.decode("utf-8", "surrogateescape").split("\0"))
    for entry in fields:
        if not entry:
            continue
        status, path = entry[:2], entry[3:]
        yield path, status
        if "R" in status or "C" in status:
            yield next(fields), f"{status} origin"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def no_j_drive(path):
    raw = str(path).replace("/", "\\")
    if raw.startswith("\\\\"):
        raise ValueError("Use a local drive path without a Windows device or network prefix.")
    if PureWindowsPath(raw).drive.casefold() == "j:":
        raise ValueError("The J drive is outside the pilot's scope.")


def local_evidence(repo, value):
    no_j_drive(value)
    location = value.resolve()
    no_j_drive(location)
    # These files are controlled by the coordinator, outside the worker tree
    # and outside Git's metadata directory.
    metadata = git_text(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if location.is_relative_to(repo.resolve()) or location.is_relative_to(Path(metadata).resolve()):
        raise ValueError(f"Keep coordinator evidence outside the candidate checkout: {location}.")
    return location


def waiver_shrunk(before, after, entry=False):
    """Compare arrays as multisets and numeric limits only in the shrinking direction."""
    if type(before) is not type(after):
        return False
    if isinstance(before, dict):
        if entry and before.keys() != after.keys():
            return False
        return all(key in before and waiver_shrunk(before[key], value, entry)
                   for key, value in after.items())
    if isinstance(before, list):
        return waiver_entries_shrunk(before, after)
    if type(before) is int:
        return 0 <= after <= before
    return before == after


def waiver_entries_shrunk(before, after):
    # Match each surviving entry to a separate old entry. Reassign a previous
    # match when a smaller allowance could have used another available entry.
    candidates = [[i for i, old in enumerate(before) if waiver_shrunk(old, new, True)] for new in after]
    matched = {}

    def assign(new, seen):
        for old in candidates[new]:
            if old in seen:
                continue
            seen.add(old)
            if old not in matched or assign(matched[old], seen):
                matched[old] = new
                return True
        return False

    return all(assign(new, set()) for new in sorted(range(len(after)), key=lambda i: len(candidates[i])))


def unique_waiver_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Repeated waiver field {key}.")
        result[key] = value
    return result


def waiver_problems(repo, base, tip, changes, explicit):
    for path in dict.fromkeys(changes):
        if path_key(path) not in explicit and path.rsplit("/", 1)[-1].casefold() not in WAIVER_NAMES:
            continue
        revisions = [git(repo, "cat-file", "blob", f"{rev}:{path}", allowed=(0, 128))
                     for rev in (base, tip)]
        before, after = (result.stdout if result.returncode == 0 else None for result in revisions)
        if before == after:
            continue
        if after is None:
            yield f"Waiver removed: {path}."
            continue
        if before is None:
            yield f"Waiver added: {path}."
            continue
        try:
            valid = waiver_shrunk(json.loads(before, object_pairs_hook=unique_waiver_fields),
                                   json.loads(after, object_pairs_hook=unique_waiver_fields))
        except (ValueError, UnicodeError):
            valid = False
        if not valid:
            yield f"Waiver increased or its authority could not be verified: {path}."
