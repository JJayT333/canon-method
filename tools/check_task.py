"""Compare an independent review with the original task and the actual delivery."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path


def read_brief(path):
    content = path.read_text(encoding="utf-8-sig")
    sections = re.split(r"^## Done when[ \t]*$", content, flags=re.M)
    if len(sections) != 2:
        raise ValueError("Expected one '## Done when' heading in the original task.")
    fields = {}
    for field in ("Scope", "Builder", "Reviewer", "Deliver to"):
        values = re.findall(rf"^{field}:[ \t]*(\S[^\n]*)$", sections[0], flags=re.M)
        if len(values) != 1:
            raise ValueError(f"State {field!r} once above the numbered outcomes.")
        fields[field] = values[0].strip().casefold()
    if fields["Builder"] == fields["Reviewer"]:
        raise ValueError("Choose a reviewer different from the builder.")
    section = re.split(r"^#{1,2} ", sections[1], maxsplit=1, flags=re.M)[0]
    items = {}
    for line in section.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"(\d+(?:\.\d+)*)\. (\S.*)", line.strip())
        if not match or match[1] in items:
            raise ValueError(f"Expected a unique numbered outcome on this line: {line}")
        items[match[1]] = match[2]
    if not items:
        raise ValueError("The task has no numbered outcomes.")
    return items, hashlib.sha256(content.encode("utf-8")).hexdigest()


def git(repo, *args):
    return subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repo), *args],
        check=True, capture_output=True, encoding="utf-8", errors="replace",
    ).stdout.strip()


def check_split(items, cards):
    owners = {}
    problems = []
    for card in cards:
        assigned, _ = read_brief(card)
        for number, outcome in assigned.items():
            if number not in items:
                problems.append(f"{card}: unknown master item {number}.")
            elif outcome != items[number]:
                problems.append(f"{card}: item {number} differs from the master: {items[number]}")
            if number in owners:
                problems.append(f"Item {number} belongs to both {owners[number]} and {card}.")
            owners[number] = card
    problems.extend(f"{n}. {outcome} | No owner." for n, outcome in items.items() if n not in owners)
    return problems


def compare(items, digest, review, revision):
    problems = []
    if review.get("brief") != digest:
        problems.append("The review does not match the original task.")
    if review.get("revision") != revision:
        problems.append("The review does not match the current delivery.")
    results = review.get("results")
    remaining = review.get("remaining")
    if not isinstance(results, list) or not isinstance(remaining, list):
        raise ValueError("The review must contain results and remaining lists.")
    for reason in remaining:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Each remaining finding needs a reason.")
        problems.append(reason)
    seen = set()
    passed = []
    full_labels = {f"{number}. {outcome}": number for number, outcome in items.items()}
    for result in results:
        if not isinstance(result, dict):
            raise ValueError("Expected one review result per numbered outcome.")
        item = result.get("item")
        if isinstance(item, str):
            item = full_labels.get(item, item)
        if not isinstance(item, str) or item not in items or item in seen:
            raise ValueError(f"Unknown or repeated outcome: {item!r}")
        seen.add(item)
        title = f"{item}. {items[item]}"
        observed = result.get("observed")
        check = result.get("check")
        if result.get("status") != "passed":
            problems.append(f"{title} | {result.get('status')}: {observed or 'No observation supplied.'}")
        elif not all(isinstance(v, str) and v.strip() for v in (check, observed)):
            problems.append(f"{title} | Missing replay steps or observation.")
        else:
            passed.append(f"{title} | {check} | {observed}")
    problems.extend(f"{i}. {title} | No review returned." for i, title in items.items() if i not in seen)
    return problems, passed


def main():
    # Preserve embedded CRLF in the original worker footer on Windows.
    sys.stdout.reconfigure(newline="\n")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path)
    parser.add_argument("review", type=Path, nargs="?", help="Omit before dispatch to get the task fingerprint.")
    delivery = parser.add_mutually_exclusive_group()
    delivery.add_argument("--repo", type=Path, help="Clean candidate checkout, with the delivery commit checked out.")
    delivery.add_argument("--file", type=Path, help="Delivered file for work outside Git.")
    parser.add_argument("--split", nargs="+", type=Path, metavar="CARD",
                        help="Check that the work cards cover every master outcome exactly once.")
    parser.add_argument("--pilot", type=Path, help="Coordinator's local Git pilot contract.")
    parser.add_argument("--card-only", action="store_true", help="Explicit coverage check without pilot certification.")
    parser.add_argument("--launches", type=Path, help="Coordinator launch and integrated suite evidence.")
    parser.add_argument("--review-extra", type=Path, action="append", default=[],
                        help="Another required independent review, in contract order.")
    parser.add_argument("--events", type=Path, help="External append-only event file.")
    checkpoints = parser.add_mutually_exclusive_group()
    checkpoints.add_argument("--event", choices=("assignment", "checkpoint", "review", "blocked", "join"))
    checkpoints.add_argument("--resume", action="store_true", help="Compare a preserved checkout to its last event.")
    parser.add_argument("--group", help="Name of the assignment to observe.")
    parser.add_argument("--note", default="", help="Short observation to record with an event.")
    args = parser.parse_args()
    if args.pilot:
        if args.card_only:
            parser.error("Choose either --pilot or --card-only.")
        if not args.repo or args.file:
            parser.error("The local pilot requires a candidate Git checkout.")
        if args.split and (args.review or args.launches or args.review_extra or args.event or args.resume):
            parser.error("Check the assignment split before recording events or reviewing a candidate.")
        if (args.group or args.note) and not (args.event or args.resume):
            parser.error("Use the event group and note with --event or --resume.")
        if args.events and not (args.event or args.resume or args.review or args.launches):
            parser.error("Use the event file with recovery or candidate verification.")
        from check_task_git import local_evidence, no_j_drive
        from check_task_pilot import run_pilot

        no_j_drive(args.repo)
        args.repo = args.repo.resolve()
        no_j_drive(args.repo)
        args.brief = local_evidence(args.repo, args.brief)
        items, digest = read_brief(args.brief)
        return run_pilot(args, items, digest, read_brief, compare)
    if args.launches or args.review_extra or args.events or args.event or args.resume or args.group or args.note:
        parser.error("Supply --pilot with the pilot evidence and event options.")
    if args.repo and not args.card_only:
        parser.error("Git delivery requires --pilot. Use --card-only to check written-card coverage alone.")
    if args.split and (args.repo or args.file):
        parser.error("Legacy assignment checks accept only the group cards.")
    items, digest = read_brief(args.brief)
    if args.split:
        if args.review:
            parser.error("Check the assignment split before reviewing a candidate.")
        problems = check_split(items, args.split)
        for line in problems:
            print(line)
        if not problems:
            print(f"All {len(items)} master outcomes assigned exactly once.")
        return int(bool(problems))
    if args.review is None:
        if args.repo or args.file:
            parser.error("Supply the independent review when checking a delivery.")
        print(digest)
        return 0
    problems = []
    if args.repo:
        revision = git(args.repo, "rev-parse", "--verify", "HEAD^{commit}")
        if git(args.repo, "status", "--porcelain=v1", "--untracked-files=all", "--ignore-submodules=none"):
            problems.append("Candidate checkout has uncommitted files.")
    elif args.file:
        with args.file.open("rb") as stream:
            revision = hashlib.file_digest(stream, "sha256").hexdigest()
    else:
        parser.error("Supply the candidate checkout or delivered file.")
    review = json.loads(args.review.read_text(encoding="utf-8-sig"))
    if not isinstance(review, dict):
        raise ValueError("Expected a review object.")
    missing, passed = compare(items, digest, review, revision)
    matches_delivery = not problems and review.get("brief") == digest and review.get("revision") == revision
    problems.extend(missing)
    print("Still open" if problems else "All written card outcomes have review evidence (card-only check)")
    for line in problems:
        print(f"  {line}")
    print(f"Delivery {revision}")
    if matches_delivery:
        print(f"Review evidence for {len(passed)} of {len(items)} requested outcomes.")
        for line in passed:
            print(f"  {line}")
    return int(bool(problems))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.CalledProcessError, KeyError, TypeError, AttributeError, re.error) as error:
        print(f"Still open. {getattr(error, 'stderr', None) or error}", file=sys.stderr)
        sys.exit(2)
