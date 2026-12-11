"""The opt-in Canon pilot for a named local Git delivery."""

import re
from pathlib import Path

from check_task_evidence import (
    KINDS, evidence_path, independence_key, item_problems, json_object, launch_problems, model, nonempty,
    qualification, reconciliation_problems, suite_problems, worker_return,
)
from check_task_git import (
    ancestor, branch_ref, branch_tip, changed_paths, changed_state, commit, digest,
    git_text, has_file, introduced_commits, local_evidence, no_j_drive, path_key, paths, scope_problems,
    waiver_problems,
)
from check_task_launcher import parse_json
from check_task_recovery import assignment_problems, read_event_file, recovery, snapshot, worktree_problems
from check_task_sources import SourceCoverage


def card_field(path, name):
    header = path.read_text(encoding="utf-8-sig").split("## Done when", 1)[0]
    values = re.findall(rf"^{name}:[ \t]*(\S[^\r\n]*)$", header, re.M)
    if len(values) != 1:
        raise ValueError(f"{path}: state {name} once above the numbered outcomes.")
    return values[0].strip()


class Pilot:
    def __init__(self, args, items, brief_digest, read_brief):
        self.args = args
        self.items = items
        self.brief_digest = brief_digest
        no_j_drive(args.repo)
        self.repo = args.repo.resolve()
        no_j_drive(self.repo)
        if self.repo != Path(git_text(self.repo, "rev-parse", "--show-toplevel")).resolve():
            raise ValueError(f"Use the candidate checkout root: {self.repo}.")
        manifest = local_evidence(self.repo, args.pilot)
        self.directory = manifest.parent
        self.contract_digest = digest(manifest)
        self.data = json_object(manifest)
        self.events = evidence_path(self.repo, self.directory, self.data.get("events"), trusted_source=True)
        if args.events and local_evidence(self.repo, args.events) != self.events:
            raise ValueError("Use the event record pinned by the pilot contract.")
        if self.events in {manifest, args.brief}:
            raise ValueError("Use a separate file for the pinned event record.")
        if self.data.get("master") != brief_digest:
            raise ValueError("The pilot contract is pinned to a different master card.")
        self.base = commit(self.repo, self.data["base"])
        self.destination = branch_ref(self.repo, self.data["destination"])
        release = self.data.get("release")
        self.release = branch_ref(self.repo, release) if release else None
        if self.release == self.destination:
            raise ValueError("Choose distinct local delivery and release branches.")
        if self.data.get("release_required") is True and not self.release:
            raise ValueError("Specify the required release branch.")
        tip = branch_tip(self.repo, self.destination)
        self.problems = []
        if tip and not ancestor(self.repo, self.base, tip):
            self.problems.append(f"Pinned base is outside destination ancestry: {self.destination}.")
        self.check_card(args.brief)
        self.groups = self.data["groups"]
        self.card_paths = {args.brief}
        self.card_paths.update(self.file(group["card"]) for group in self.groups.values() if "card" in group)
        invent = self.file(self.data["inventory"])
        if self.events in self.card_paths or self.events == invent:
            raise ValueError("Keep the pinned event record separate from cards and source inventory.")
        self.inventory_digest = digest(invent)
        if self.inventory_digest != self.data.get("inventory_sha256"):
            self.problems.append("The original source inventory differs from the pinned assignment digest.")
        self.sources = SourceCoverage(self.repo, self.directory, json_object(invent), items, self.card_paths, self.data["items"])
        self.problems.extend(self.sources.problems)
        self.reviewers = self.data["reviewers"]
        reviewer_names = [qualification(policy)[0] for policy in self.reviewers]
        card_names = [model(name) for name in card_field(args.brief, "Reviewer").split(",")]
        if not reviewer_names or reviewer_names != card_names or len(set(reviewer_names)) != len(reviewer_names):
            self.problems.append("The master needs the same distinct qualified reviewers as the pilot contract.")
        self.forbidden = paths(self.data.get("forbidden", []))
        self.check_scope_field(args.brief, "Forbidden files", self.forbidden)
        self.waivers = paths(self.data.get("waivers", []))
        self.owners = {}
        self.owned_paths = []
        self.assigned = {}
        self.group_cards = {}
        self.group_worktrees = {}
        for name, group in self.groups.items():
            self.add_group(name, group, read_brief, reviewer_names)
        for item in items.keys() - self.assigned.keys():
            self.problems.append(f"{item}. {items[item]} | No owner.")
        self.check_plan()

    def file(self, value):
        return evidence_path(self.repo, self.directory, value)

    def check_card(self, card):
        if card_field(card, "Base") != self.base:
            raise ValueError(f"{card}: Base differs from the pinned pilot base.")
        if card_field(card, "Deliver to") != self.data["destination"]:
            raise ValueError(f"{card}: Deliver to differs from the named local destination.")

    def check_scope_field(self, card, field, planned):
        declared = paths(parse_json(card_field(card, field)))
        for path in declared.keys() - planned.keys():
            self.problems.append(f"{card.name}: {field} lists {declared[path]} outside the pilot contract.")
        for path in planned.keys() - declared.keys():
            self.problems.append(f"{card.name}: {field} omits {planned[path]} from the pilot contract.")

    def add_group(self, name, group, read_brief, reviewers):
        card = self.file(group["card"]) if "card" in group else self.args.brief
        self.check_card(card)
        assigned, card_digest = read_brief(card)
        self.group_cards[name] = (assigned, card_digest)
        original = self.directory / Path(group["worktree"])
        no_j_drive(original)
        original = original.resolve()
        no_j_drive(original)
        if original in self.group_worktrees.values():
            self.problems.append(f"{name}: group worktree overlaps another assignment: {original}.")
        self.group_worktrees[name] = original
        if len(self.groups) > 1 and "card" not in group:
            self.problems.append(f"{name}: grouped assignments need a separate child card.")
        expected, _ = qualification(group["builder"])
        if model(card_field(card, "Builder")) != expected:
            self.problems.append(f"{name}: pinned builder differs from the card.")
        if independence_key(expected) in {independence_key(name) for name in reviewers}:
            self.problems.append(f"{name}: builder and reviewer resolve to the same model {expected}.")
        owned = paths(group["owned"])
        self.owned_paths.extend(owned.values())
        local_forbidden = paths(group.get("forbidden", []))
        self.check_scope_field(card, "Owned files", owned)
        if card == self.args.brief:
            if local_forbidden:
                self.problems.append(f"{name}: declare forbidden files on the master for a single card.")
        else:
            self.check_scope_field(card, "Forbidden files", local_forbidden)
        forbidden = self.forbidden | local_forbidden
        if not owned:
            self.problems.append(f"{name}: specify the owned files before assignment.")
        self.problems.extend(scope_problems(owned.values(), owned, forbidden, name))
        for key, path in owned.items():
            for previous, owner in self.owners.items():
                if key == previous or key.startswith(previous + "/") or previous.startswith(key + "/"):
                    self.problems.append(f"Overlapping ownership of {path}: {owner} and {name}.")
            self.owners[key] = name
        if self.file(group["return"]) == self.events:
            raise ValueError(f"{name}: keep the event record separate from the builder return.")
        for item, wording in assigned.items():
            if item in self.assigned:
                self.problems.append(f"Item {item} belongs to both {self.assigned[item]} and {name}.")
            self.assigned[item] = name
            if item not in self.items:
                self.problems.append(f"{name}: unknown master item {item}.")
            elif wording != self.items[item]:
                self.problems.append(f"{name}: item {item} differs from the master: {self.items[item]}.")

    def check_plan(self):
        proof = self.data["items"]
        for number in proof.keys() - self.items.keys():
            self.problems.append(f"Proof policy names unknown item {number}.")
        for number in self.items:
            item = proof.get(number, {})
            if item.get("kind") not in KINDS or not nonempty(item.get("expected")):
                self.problems.append(f"Item {number} needs a proof kind and expected result before assignment.")
            if item.get("kind") in {"test", "mounted_fixture"} and not nonempty(item.get("command")):
                self.problems.append(f"Item {number} needs the original runner command.")
            if item.get("kind") == "app_walk" and not nonempty(item.get("entry")):
                self.problems.append(f"Item {number} needs the application's normal entry point.")
            if "red" in item and not all(nonempty(item["red"].get(key)) for key in ("command", "failure")):
                self.problems.append(f"Item {number} needs the base reproduction command and failure signature.")
        suite = self.data["suite"]
        if not nonempty(suite.get("command")) or not nonempty(suite.get("terminal")):
            raise ValueError("State the integrated command and terminal count pattern before assignment.")
        if not {"failed", "skipped"} <= re.compile(suite["terminal"]).groupindex.keys():
            raise ValueError("The suite terminal pattern needs named failed and skipped counts.")
        skip_count = suite.get("max_skipped", 0)
        if type(skip_count) is not int or skip_count < 0:
            raise ValueError("The suite skip limit must be a nonnegative integer.")
        for interface, inspected in self.data.get("interfaces", {}).items():
            consumers = paths(inspected["consumers"])
            if path_key(interface) not in self.owners or not consumers or not nonempty(inspected.get("observation")):
                self.problems.append(f"Before assigning {interface}, name its owner, consumers and inspection.")
            for path in consumers.values():
                if path_key(path) not in self.owners and not has_file(self.repo, self.base, path):
                    self.problems.append(f"{interface}: consumer {path} is absent at base and has no owner.")

    def review(self, compare, event_records=None):
        args = self.args
        head = git_text(self.repo, "rev-parse", "--verify", "HEAD^{commit}")
        problems = list(self.problems)
        reads_event_file = event_records is None
        if reads_event_file:
            event_records, event_problem = read_event_file(self)
            if event_problem:
                problems.append(event_problem)
        based = ancestor(self.repo, self.base, head)
        if not based:
            problems.append(f"Candidate {head} does not descend from the pinned base {self.base}.")
        problems.extend(f"Candidate has uncommitted path {path} ({status})."
                        for path, status in changed_state(self.repo, self.owned_paths))
        target = branch_tip(self.repo, self.destination)
        if not target or not ancestor(self.repo, head, target):
            problems.append(f"Candidate is outside the named local destination {self.data['destination']}.")
        release_tip = branch_tip(self.repo, self.release) if self.release else None
        included = bool(release_tip and ancestor(self.repo, head, release_tip))
        if based:
            problems.extend(self.history_problems(head, self.owners, self.forbidden, "Candidate"))
        for interface, observation in self.data.get("interfaces", {}).items():
            for path in [interface, *observation["consumers"]]:
                if not has_file(self.repo, head, path) and not has_file(self.repo, self.base, path):
                    problems.append(f"{interface}: declared file {path} is absent from the base and candidate.")
        release_claimed = bool(self.data.get("release_required"))
        evidence = {}
        receipt_path = None
        if args.launches:
            receipt_path = local_evidence(self.repo, args.launches)
            if receipt_path == self.events:
                raise ValueError("Keep launcher evidence and the event record separate.")
            evidence = json_object(receipt_path)
        receipt_directory = receipt_path.parent if receipt_path else self.directory
        if evidence.get("contract") != self.contract_digest:
            problems.append("Launcher evidence is missing or belongs to a different pilot contract.")
        run_ids = set()
        authors = set()
        group_states = {}
        for name, group in self.groups.items():
            record = evidence.get("builders", {}).get(name, {})
            problems.extend(assignment_problems(self, name, event_records, record))
            original = self.group_worktrees[name]
            revision = record.get("revision")
            try:
                group_state, note = snapshot(self, name, original)
                group_states[name] = group_state
                returned = group_state["return"]
                problems.extend(worktree_problems(self, name, group_state, event_records, revision))
            except (ValueError, OSError) as error:
                returned, note = worker_return(self.file(group["return"]))
                problems.append(f"{name}: original worktree is unavailable. {error}")
            if note:
                # Preserve the worker's original footer, including its line endings.
                problems.append(f"{name}: {note}")
            if revision:
                commit(self.repo, revision)
                if ancestor(self.repo, self.base, revision) and ancestor(self.repo, revision, head):
                    owned = paths(group["owned"])
                    forbidden = self.forbidden | paths(group.get("forbidden", []))
                    problems.extend(self.history_problems(revision, owned, forbidden, name))
                    # Final join content for a group's files must still match its delivered tree.
                    final_drift = (path for path in changed_paths(self.repo, revision, head)
                                   if path_key(path) in owned)
                    problems.extend(f"{name}: joined bytes or mode differ for {path}." for path in final_drift)
                else:
                    problems.append(f"{name}: builder revision {revision} is outside the pinned base or candidate.")
            else:
                problems.append(f"{name}: builder revision is missing.")
            problems.extend(launch_problems(self.repo, receipt_directory, name, record, group["builder"],
                             self.group_cards[name][1], revision, returned,
                         returned_path=self.file(group["return"])))
            check_session(record, run_ids, problems)
            if independence_key(record.get("served_model")):
                authors.add(independence_key(record["served_model"]))
        problems.extend(suite_problems(self.repo, receipt_directory,
                        self.data["suite"], evidence.get("suite"), head))
        review_paths = ([args.review] if args.review else []) + args.review_extra
        if len(review_paths) != len(self.reviewers):
            problems.append(f"Required separate reviews: {len(self.reviewers)}. Received: {len(review_paths)}.")
        actual_reviewers = set()
        for index, (path, policy) in enumerate(zip(review_paths, self.reviewers)):
            path = local_evidence(self.repo, path)
            if path == self.events:
                raise ValueError("Keep independent review and the event record separate.")
            if path == receipt_path:
                raise ValueError("Store reviewer output and coordinator launcher evidence separately.")
            review = json_object(path)
            errors, _ = compare(self.items, self.brief_digest, review, head)
            problems.extend(errors)
            problems.extend(reconciliation_problems(review, self.inventory_digest, self.items, self.sources))
            records = evidence.get("reviewers", [])
            record = records[index] if index < len(records) else {}
            if not self.problems:
                run = record.get("run_id")
                walks = evidence.get("walks", {}).get(run, {})
                problems.extend(item_problems(self.repo, path.parent, self.data, review, self.items, head,
                                             run, walks, receipt_directory))
            label = f"Reviewer {policy['model']}"
            problems.extend(launch_problems(self.repo, receipt_directory, label, record, policy, self.brief_digest, head, digest(path), review=review))
            check_session(record, run_ids, problems)
            if record.get("access") != "read_only":
                problems.append(f"{label}: the actual read-only session is unproved.")
            actual = independence_key(record.get("served_model"))
            if actual and (actual in authors or actual in actual_reviewers):
                problems.append(f"{label}: actual model {actual} is not independent.")
            actual_reviewers.add(actual)
            release_claimed |= review.get("release_claimed") is True
        if head != git_text(self.repo, "rev-parse", "--verify", "HEAD^{commit}") or target != branch_tip(
            self.repo, self.destination
        ) or release_tip != (branch_tip(self.repo, self.release) if self.release else None):
            problems.append("A checked Git revision or branch moved during verification.")
        if not problems:
            if reads_event_file and read_event_file(self) != (event_records, None):
                problems.append("The pinned event record changed during verification.")
            if any(changed_state(self.repo, self.owned_paths)):
                problems.append("The checkout became dirty during verification.")
            for name, previous in group_states.items():
                try:
                    latest, _ = snapshot(self, name, self.group_worktrees[name])
                    if latest != previous:
                        problems.append(f"{name}: original worktree or return moved during verification.")
                except (ValueError, OSError) as error:
                    problems.append(f"{name}: {error}")
        local = not problems
        if release_claimed and not included:
            problems.append(f"Release inclusion is open for {self.data.get('release') or 'the unnamed release'}.")
        print("Still open" if problems else "All requested pilot outcomes have independent review evidence")
        for problem in problems:
            print(problem, end="" if problem.endswith("\n") else "\n")
        print(f"Delivery {head}")
        if local:
            print(f"Independent review evidence for {len(self.items)} of {len(self.items)} requested outcomes.")
            if target == head:
                print(f"Local candidate {self.data['destination']}: reviewed at the exact branch tip.")
            else:
                print(f"Local candidate {self.data['destination']}: reviewed revision included as an ancestor.")
                print(f"Current destination tip {target} needs its own review.")
        else:
            print(f"Local candidate {self.data['destination']}: open.")
        state = "included" if included else "outside ancestry" if release_tip else "unassessed"
        print(f"Release {self.data.get('release') or '(unspecified)'}: {state}.")
        print("Deployment: unassessed. Owner acceptance: unassessed.")
        return int(bool(problems))

    def history_problems(self, head, owned, forbidden, label):
        tips = [(self.base, head), *introduced_commits(self.repo, self.base, head)]
        problems = []
        for before, after in dict.fromkeys(tips):
            changes = list(changed_paths(self.repo, before, after))
            problems.extend(scope_problems(changes, owned, forbidden, label))
            problems.extend(waiver_problems(self.repo, before, after, changes, self.waivers))
        return list(dict.fromkeys(problems))


def check_session(record, sessions, problems):
    run = record.get("run_id")
    if run and run in sessions:
        problems.append(f"Launcher session {run} was reused across roles.")
    if run:
        sessions.add(run)


def run_pilot(args, items, brief_digest, read_brief, compare):
    pilot = Pilot(args, items, brief_digest, read_brief)
    if args.event or args.resume:
        return recovery(pilot, compare)
    if args.review or args.review_extra or args.launches:
        return pilot.review(compare)
    if args.split:
        declared = {pilot.file(group["card"]) for group in pilot.groups.values() if "card" in group}
        supplied = {local_evidence(pilot.repo, card) for card in args.split}
        if supplied != declared or len(args.split) != len(declared):
            pilot.problems.append("The supplied child cards differ from the pilot assignment.")
    events, _ = read_event_file(pilot)
    assigned_groups = {event["group"] for event in events if event["event"] == "assignment"}
    for name, repo in pilot.group_worktrees.items():
        try:
            state, _ = snapshot(pilot, name, repo)
            if state["return"] is not None and name not in assigned_groups:
                pilot.problems.append(f"{name}: existing worker return has no assignment in the pinned event record.")
            if state["revision"] != pilot.base:
                pilot.problems.append(f"{name}: original worktree HEAD {state['revision']} differs from the agreed base {pilot.base}.")
            pilot.problems.extend(worktree_problems(pilot, name, state, [], None))
        except (ValueError, OSError) as error:
            pilot.problems.append(f"{name}: original worktree is unavailable. {error}")
    for problem in pilot.problems:
        print(problem)
    if not pilot.problems:
        print(f"Pilot assignment checked for {len(items)} outcomes. Contract {pilot.contract_digest}")
    return int(bool(pilot.problems))
