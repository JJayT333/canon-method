"""Append observations and reconcile a preserved worktree after interruption."""

import hashlib
import json
import os
import secrets
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from check_task_evidence import worker_return
from check_task_git import changed_state, digest, git_text


@contextmanager
def locked(stream):
    # Append and the prior-event check share a lock. A crashed process
    # releases it without deleting or rewriting the event file.
    stream.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def event_rows(stream, pilot):
    rows = []
    previous = None
    for number, line in enumerate(stream, 1):
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            return rows, f"Event record ends at a malformed entry on line {number}; preserved intact."
        if not line.endswith(b"\n") or not isinstance(event, dict) or "group" not in event:
            return rows, f"Event record ends at an incomplete entry on line {number}; preserved intact."
        if (event.get("contract") != pilot.contract_digest or event.get("ledger") != str(pilot.events)
                or event["group"] not in pilot.groups or event.get("previous") != previous
                or "previous" not in event or "record_sha256" in event):
            return rows, f"Event record disagrees with its pinned ledger or prior record on line {number}."
        previous = hashlib.sha256(line).hexdigest()
        event["record_sha256"] = previous
        rows.append(event)
    return rows, None


def checkout_snapshot(repo, owned=()):
    if not repo.is_dir() or Path(git_text(repo, "rev-parse", "--show-toplevel")).resolve() != repo:
        raise ValueError(f"Original worktree is unavailable: {repo}.")
    revision = git_text(repo, "rev-parse", "--verify", "HEAD^{commit}")
    branch = git_text(repo, "rev-parse", "--abbrev-ref", "HEAD")
    changes = {}
    for path, status in changed_state(repo, owned):
        file = repo / path
        if file.is_symlink():
            working = {"symlink": os.readlink(file)}
        elif not file.resolve().is_relative_to(repo):
            working = "points outside worktree"
        elif file.is_file():
            working = {"sha256": digest(file)}
        elif file.is_dir():
            working = "directory or nested repository"
        else:
            working = "absent"
        changes[path] = {
            "status": status,
            "index": git_text(repo, "--literal-pathspecs", "ls-files", "--stage", "--", path),
            "working": working,
        }
    return {
        "worktree": str(repo),
        "revision": revision,
        "branch": branch,
        "changes": changes,
    }


def snapshot(pilot, name, repo=None):
    state = checkout_snapshot(repo or pilot.repo, pilot.groups[name]["owned"])
    returned, note = worker_return(pilot.file(pilot.groups[name]["return"]))
    state["return"] = returned
    return state, note


def read_event_file(pilot):
    if not pilot.events.is_file():
        return [], f"Pinned event record is missing: {pilot.events}."
    with pilot.events.open("rb") as stream:
        rows, problem = event_rows(stream, pilot)
    if not rows and not problem:
        problem = f"Pinned event record is empty: {pilot.events}."
    return rows, problem


def assignment_problems(pilot, name, events, receipt):
    assignments = [row for row in events if row["group"] == name and row.get("event") == "assignment"]
    if len(assignments) != 1:
        yield f"{name}: exactly one assignment is required in the pinned event record."
        return
    row = assignments[0]
    state = row.get("state", {})
    if (state.get("worktree") != str(pilot.group_worktrees[name])
            or state.get("revision") != pilot.base or state.get("changes") != {} or state.get("return")
            or not row.get("assignment_id")):
        yield f"{name}: the recorded assignment does not match the clean pinned start."
    if receipt.get("assignment_sha256") != row["record_sha256"]:
        yield f"{name}: builder launch is missing the matching assignment receipt."


WORKTREE_EVENTS = {"assignment", "checkpoint", "blocked"}


def worktree_problems(pilot, name, state, events, revision):
    repo = pilot.group_worktrees[name]
    for path, detail in state["changes"].items():
        yield f"{name}: original worktree {repo} preserves dirty path {path} ({detail['status']}), {detail['working']}."
    if revision and revision != state["revision"]:
        yield f"{name}: original worktree HEAD {state['revision']} differs from the builder return {revision}."
    for row in events:
        if row.get("group") != name or row.get("event") not in WORKTREE_EVENTS:
            continue
        if row.get("contract") != pilot.contract_digest or row.get("state", {}).get("worktree") != str(repo):
            yield f"{name}: recorded worktree or contract differs from the pinned original."
            return
    prior = next((row for row in reversed(events)
                  if row.get("group") == name and row.get("event") in WORKTREE_EVENTS), None)
    if prior and prior["state"]["changes"] and not state["changes"]:
        paths = ", ".join(sorted(prior["state"]["changes"]))
        yield f"{name}: record the clean return on the original worktree for prior dirty paths {paths}."


def report_resume(pilot, name, last, state, note, problem):
    issues = list(pilot.problems)
    if problem:
        issues.append(problem)
    if not last:
        issues.append(f"{name}: no prior assignment event.")
    else:
        print(f"{name}: last event {last['event']} at revision {last['state']['revision']}.")
        if last["contract"] != pilot.contract_digest:
            issues.append("Current pilot contract differs from the last event.")
        prior = last["state"]
        originals = last.get("original_states", {})
        if name in originals and state["worktree"] == originals[name]["worktree"]:
            prior = originals[name]
        for group, expected in originals.items():
            repo = pilot.group_worktrees[group]
            try:
                live, return_issue = snapshot(pilot, group, repo)
                if return_issue:
                    issues.append(f"{group}: {return_issue}")
                issues.extend(worktree_problems(pilot, group, live, [], expected["revision"]))
                if live != expected:
                    issues.append(f"{group}: original worktree or return changed since the verified join.")
            except (ValueError, OSError) as error:
                issues.append(f"{group}: {error}")
        for field in ("worktree", "revision", "branch", "return"):
            if state[field] != prior[field]:
                issues.append(f"{field} changed since the last event.")
        for path in sorted(state["changes"].keys() | prior["changes"].keys()):
            if state["changes"].get(path) != prior["changes"].get(path):
                issues.append(f"Changed since the last event: {path}.")
    if note:
        issues.append(note)
    if last and (last["event"] != "join" or last.get("verified") is not True):
        issues.append("A verified join is still outstanding.")
    print(f"Current {state['branch']} at {state['revision']} in {state['worktree']}.")
    for path, detail in state["changes"].items():
        issues.append(f"Preserved {path} ({detail['status']}), {detail['working']}.")
    if issues:
        print("Still open")
        for issue in issues:
            print(issue, end="" if issue.endswith("\n") else "\n")
        for number, title in pilot.group_cards[name][0].items():
            print(f"{number}. {title} | Awaiting verified delivery.")
    else:
        print("Recorded join and current worktree agree.")
    return int(bool(issues))


def recovery(pilot, compare):
    args = pilot.args
    if not args.group and len(pilot.groups) != 1:
        raise ValueError("Specify the group to observe in the pinned event record.")
    name = args.group or next(iter(pilot.groups))
    if name not in pilot.groups:
        raise ValueError(f"Unknown work group {name}.")
    log = pilot.events
    state, note = snapshot(pilot, name)
    if args.resume:
        rows, problem = read_event_file(pilot)
        last = next((row for row in reversed(rows) if row["group"] == name), None)
        return report_resume(pilot, name, last, state, note, problem)
    if log.exists() and not log.is_file():
        raise ValueError(f"Expected an event file at {log}.")
    with log.open("a+b", buffering=0) as stream, locked(stream):
        rows, problem = event_rows(stream, pilot)
        last = next((row for row in reversed(rows) if row["group"] == name), None)
        if problem:
            raise ValueError(problem)
        if pilot.problems:
            raise ValueError("\n".join(pilot.problems))
        if args.event in {"assignment", "checkpoint", "blocked"} and pilot.repo != pilot.group_worktrees[name]:
            raise ValueError(f"{name}: use the pinned original group worktree for this event.")
        if args.event == "assignment":
            if last or state["changes"] or state["revision"] != pilot.base or state["return"]:
                raise ValueError("Assignment requires an unused, clean checkout at the pinned base.")
        elif not last:
            raise ValueError(f"{name}: record the assignment before the {args.event} event.")
        elif last["contract"] != pilot.contract_digest:
            raise ValueError("The event belongs to a different contract.")
        prior = next((row for row in reversed(rows)
                      if row["group"] == name and row["event"] in WORKTREE_EVENTS), None)
        disposition = None
        if args.event in WORKTREE_EVENTS and prior and prior["state"]["changes"] and not state["changes"]:
            if not args.note.strip() or not state["return"] or note:
                raise ValueError(f"{name}: record the dirty paths' disposition and actual clean worker return.")
            disposition = prior["state"]["changes"]
        verified = False
        if args.event in {"review", "join"}:
            verified = pilot.review(compare, event_records=rows) == 0
            if args.event == "join" and not verified:
                raise ValueError("Join remains open; record the failed review or blocker.")
        record = {
            "event": args.event,
            "time": datetime.now(timezone.utc).isoformat(),
            "group": name,
            "contract": pilot.contract_digest,
            "ledger": str(log),
            "previous": rows[-1]["record_sha256"] if rows else None,
            "state": state,
            "note": args.note,
            "verified": verified,
        }
        if args.event == "assignment":
            record["assignment_id"] = secrets.token_hex(16)
        if disposition is not None:
            record["resolved_dirty"] = disposition
        if verified and args.event == "join":
            originals = {group: snapshot(pilot, group, repo)[0] for group, repo in pilot.group_worktrees.items()}
            if any(state["changes"] for state in originals.values()):
                raise ValueError("An original group worktree became dirty before the join event.")
            record["original_states"] = originals
        payload = (json.dumps(record) + "\n").encode("utf-8")
        stream.write(payload)
        os.fsync(stream.fileno())
    print(f"Recorded {args.event} for {name} at {state['revision']}.")
    if args.event == "assignment":
        print(f"Assignment receipt {hashlib.sha256(payload).hexdigest()}")
    return int(args.event == "review" and not verified)
