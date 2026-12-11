"""Exercise Canon's Git pilot through its public command on retained fixtures."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "check_task.py"
EXPECTED = "The agreed outcome is observable."
SUITE = "Run the disposable integration command."


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Fixture:
    def __init__(self, counts=(1,), *, app_walk=False, two_reviews=False, waiver=None):
        self.root = Path(tempfile.mkdtemp(prefix="canon-pilot-test-"))
        self.repo = self.root / "checkout"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "candidate")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@localhost")
        self.git("config", "commit.gpgsign", "false")
        (self.repo / "baseline.txt").write_text("original bytes", encoding="utf-8")
        (self.repo / ".gitignore").write_text("*.cache\n", encoding="utf-8")
        self.dump(self.repo / "waiver.json", {"file.py": 12} if waiver is None else waiver)
        self.commit("Original work")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("branch", "release", self.base)
        self.master = self.root / "master.md"
        self.manifest = self.root / "pilot.json"
        self.inventory = self.root / "inventory.json"
        self.launches = self.root / "launches.json"
        self.review_paths = [self.root / "review.json"]
        if two_reviews:
            self.review_paths.append(self.root / "review-two.json")
        self.events = self.root / "events.jsonl"
        self.assignment_receipts = {}
        self.source = self.root / "user-request.txt"
        self.driver = self.root / "exercise.py"
        self.driver.write_text(
            "import json, os, sys\nfrom datetime import datetime, timezone\nfrom pathlib import Path\n"
            "if sys.argv[1] == 'test':\n"
            "    record = json.loads(sys.argv[2])\n"
            "    found = Path('group-1.txt').exists()\n"
            "    record.update(completed=True, exit=int(not found), failed=int(not found),\n"
            "                  observed='The delivered outcome.' if found else 'Missing delivered file.')\n"
            "    print(json.dumps(record))\n"
            "    raise SystemExit(record['exit'])\n"
            "if sys.argv[1] == 'walk':\n"
            "    started = datetime.now(timezone.utc).isoformat()\n"
            "    record = json.loads(sys.argv[2])\n"
            "    result = Path('group-1.txt').read_text(encoding='utf-8').strip()\n"
            "    record.update(observed=result, started_at=started, status='completed',\n"
            "                  application_run_id=str(os.getpid()), runner=sys.executable,\n"
            "                  completed_at=datetime.now(timezone.utc).isoformat())\n"
            "    print(json.dumps(record))\n"
            "    raise SystemExit(0)\n"
            "if len(sys.argv) == 2:\n"
            "    print((Path('group-1.txt')).read_text(encoding='utf-8').strip())\n"
            "    raise SystemExit(0)\n"
            "missing = [item for item in sys.argv[2:] if not Path(item).is_file()]\n"
            "if missing:\n    print('Original defect: missing ' + ', '.join(missing))\n"
            "print(f'finished. failed={len(missing)} skipped=0')\n"
            "raise SystemExit(bool(missing))\n",
            encoding="utf-8",
        )
        self.reviewers = ["Opus", "Astra"] if two_reviews else ["Opus"]
        self.items = {str(n): f"Check original outcome {n}." for n in range(1, 1 + sum(counts))}
        self.header = (f"Scope: disposable checkout\nBase: {self.base}\n"
                       f"Builder: Sol\nReviewer: {', '.join(self.reviewers)}\n"
                       "Deliver to: candidate\n## Done when\n")
        self.source.write_text("\n".join(self.items.values()) + "\n", encoding="utf-8")
        self.inventory_data = {
            "prepared_by": "Fixture author",
            "sources": {"request": {"file": self.source.name, "sha256": sha(self.source)}},
            "outcomes": [
                {"item": number, "outcome": text, "quote": text, "line": int(number), "source": "request"}
                for number, text in self.items.items()
            ],
        }
        self.dump(self.inventory, self.inventory_data)
        groups = {}
        assignments = {}
        for index, length in enumerate(counts, 1):
            name = f"group-{index}"
            groups[name] = {
                "owned": [f"{name}.txt"], "builder": {"model": "Sol", "effort": "high"},
                "return": f"{name}-return.md",
            }
            if len(counts) > 1:
                card = self.root / f"{name}.md"
                assigned = sum(counts[:index - 1])
                assignments[card] = list(self.items)[assigned:assigned + length]
                groups[name]["card"] = card.name
                original = self.root / f"{name}-checkout"
                self.git("worktree", "add", "-q", "-b", name, str(original), self.base)
            else:
                original = self.repo
            groups[name]["worktree"] = original.name
        self.plan = {
            "base": self.base, "destination": "candidate", "events": self.events.name,
            "release": "release", "inventory": self.inventory.name, "inventory_sha256": sha(self.inventory),
            "groups": groups,
            "forbidden": ["blocked.txt"], "waivers": ["waiver.json"],
            "reviewers": [{"model": name, "effort": "high"} for name in self.reviewers],
            "suite": {"command": SUITE, "terminal": r"finished\. failed=(?P<failed>\d+) skipped=(?P<skipped>\d+)"},
            "items": {number: {"kind": "read", "expected": EXPECTED} for number in self.items},
        }
        if app_walk:
            self.plan["items"]["1"].update(
                kind="app_walk", entry="Open the shell exercise.",
                preservation="The original file is unchanged.",
                red={"command": "Reproduce the original missing group.", "failure": "Original defect: missing group-1.txt"},
            )
        self.write_card(self.master, self.items)
        self.plan["master"] = sha(self.master)
        for card, numbers in assignments.items():
            self.write_card(card, numbers)
        self.dump(self.manifest, self.plan)

    @staticmethod
    def dump(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def card_header(self, path):
        groups = list(self.plan["groups"].values())
        if path == self.master:
            forbidden = self.plan["forbidden"]
            owned = groups[0]["owned"] if len(groups) == 1 else []
        else:
            group = next(group for group in groups if group.get("card") == path.name)
            forbidden, owned = group.get("forbidden", []), group["owned"]
        scope = f"Owned files: {json.dumps(owned)}\nForbidden files: {json.dumps(forbidden)}\n"
        return scope + self.header

    def write_card(self, path, numbers):
        # Bytes make the command's normalized card digest explicit on Windows.
        rows = "".join(f"{n}. {self.items[n]}\n" for n in numbers)
        path.write_bytes((self.card_header(path) + rows).encode("utf-8"))

    def git(self, *args, repo=None):
        return subprocess.run(["git", "-C", str(repo or self.repo), *args], check=True,
                              capture_output=True, text=True).stdout

    def commit(self, title, repo=None):
        self.git("add", "--all", repo=repo)
        self.git("commit", "-qm", title, repo=repo)

    def check(self, *args, repo=None):
        command = [sys.executable, "-B", str(SCRIPT), str(self.master),
                   "--pilot", str(self.manifest), "--repo", str(repo or self.repo), *map(str, args)]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        receipt = re.search(r"Assignment receipt ([0-9a-f]{64})", result.stdout)
        if result.returncode == 0 and receipt:
            name = args[args.index("--group") + 1] if "--group" in args else next(iter(self.plan["groups"]))
            self.assignment_receipts[name] = receipt[1]
        return result

    def exercise(self, log, *args):
        run = subprocess.run([sys.executable, "-B", str(self.driver), *args],
                             cwd=self.repo, capture_output=True)
        path = self.root / log
        path.write_bytes(run.stdout + run.stderr)
        return {"log": path.name, "log_sha256": sha(path),
                "exit": run.returncode, "completed": True}

    def receipt(self, name, requested, served, brief, revision, artifact):
        launcher_output = self.root / f"{name}-launcher.json"
        self.dump(launcher_output, {"schema": "canon.launch/v1", "status": "served", "served_model": served,
                                    "run_id": name, "served_effort": "high", "revision": revision,
                                    "fixture_authoritative": True, "output_sha256": sha(artifact)})
        return {"status": "served", "requested_model": requested, "served_model": served,
                "requested_effort": "high", "served_effort": "high", "run_id": name,
                "launcher": "test fixture", "receipt": launcher_output.name,
                "receipt_sha256": sha(launcher_output),
                "brief": brief, "revision": revision, "output_sha256": sha(artifact)}

    def deliver(self, change=None, *, omit_assignment=False):
        if not omit_assignment:
            for name, group in self.plan["groups"].items():
                if name not in self.assignment_receipts:
                    assigned = self.check("--event", "assignment", "--group", name,
                                          repo=self.root / group["worktree"])
                    if assigned.returncode:
                        raise AssertionError(assigned.stdout + assigned.stderr)
        red = None
        if "red" in self.plan["items"].get("1", {}):
            red = self.exercise("red.log", "suite", "group-1.txt")
            red.update(revision=self.base, command=self.plan["items"]["1"]["red"]["command"])
        builders = {}
        suite_files = []
        for name, group in self.plan["groups"].items():
            original = self.root / group["worktree"]
            path = original / f"{name}.txt"
            path.write_text("The delivered outcome.", encoding="utf-8")
            suite_files.append(path.name)
            if change:
                change(original)
            self.commit(f"Build {name}", original)
            returned = self.root / group["return"]
            returned.write_bytes(b"Fixture builder output.\r\nUNFINISHED_ITEMS:\r\nNONE\r\n")
            builders[name] = self.receipt(name, "Sol", "gpt-6.2-sol",
                                          sha(self.root / group["card"] if "card" in group else self.master),
                                          self.git("rev-parse", "HEAD", repo=original).strip(), returned)
            builders[name]["assignment_sha256"] = self.assignment_receipts.get(name)
        if len(self.plan["groups"]) > 1:
            self.git("merge", "--no-edit", *self.plan["groups"])
        self.head = self.git("rev-parse", "HEAD").strip()
        observations = self.exercise("observation.log", "observe")
        suite = self.exercise("suite.log", "suite", *suite_files)
        suite.update(command=SUITE, revision=self.head, failed=0, skipped=0)
        result_rows = []
        walk_receipt = {}
        for index, (number, policy) in enumerate(self.plan["items"].items()):
            row = {
                "item": f"{number}. {self.items[number]}" if index % 2 == 0 else number,
                "status": "passed", "check": "Run the exercise from its ordinary entry.",
                "observed": "The delivered outcome.", "expected": policy["expected"], "kind": policy["kind"],
                "log": observations["log"], "log_sha256": observations["log_sha256"],
            }
            if policy["kind"] in {"test", "mounted_fixture"}:
                run = self.exercise(f"test-{number}.log", "test", json.dumps({
                    "kind": policy["kind"], "item": number, "revision": self.head,
                    "command": policy["command"], "expected": row["expected"], "fixture": "mounted disposable",
                }))
                row.update(log=run["log"], log_sha256=run["log_sha256"])
            if policy["kind"] == "app_walk":
                row.update(entry=policy["entry"], preservation_expected=policy["preservation"],
                           preservation_observed="The original bytes are present.", red=red)
                collected = self.exercise("walk.log", "walk", json.dumps({
                    "kind": "app_walk", "item": number, "revision": self.head,
                    "reviewer_run_id": self.reviewers[0], "entry": policy["entry"],
                    "expected": row["expected"], "action": row["check"], "application": "Disposable exercise",
                }))
                row.update(log=collected["log"], log_sha256=collected["log_sha256"])
                walk_receipt[number] = {"artifact": collected["log"], "sha256": collected["log_sha256"]}
            result_rows.append(row)
        notes = {n: f"Same intent at cited request line {n}." for n in self.plan["items"]}
        self.review = {
            "brief": sha(self.master), "revision": self.head, "results": result_rows, "remaining": [],
            "reconciliation": {"inventory": sha(self.inventory), "source_to_master": notes,
                               "master_to_source": notes.copy(), "findings": []},
        }
        self.evidence = {"contract": sha(self.manifest), "builders": builders,
                         "suite": suite, "reviewers": [], "walks": {self.reviewers[0]: walk_receipt}}
        for path, name, served in zip(self.review_paths, self.reviewers, ("claude-opus-5-5", "gpt-6.2-astra")):
            self.dump(path, self.review)
            reviewer = self.receipt(name, name, served, sha(self.master), self.head, path)
            reviewer["access"] = "read_only"
            self.evidence["reviewers"].append(reviewer)

    def update_review(self, index, payload):
        path = self.review_paths[index]
        self.dump(path, payload)
        receipt = self.evidence["reviewers"][index]
        receipt["output_sha256"] = sha(path)
        raw = self.root / receipt["receipt"]
        try:
            original = json.loads(raw.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(original, dict) and original.get("fixture_authoritative"):
            original["output_sha256"] = sha(path)
            self.dump(raw, original)
            receipt["receipt_sha256"] = sha(raw)

    def pin_inventory(self):
        self.plan["inventory_sha256"] = sha(self.inventory)
        self.dump(self.manifest, self.plan)
        if hasattr(self, "evidence"):
            self.evidence["contract"] = sha(self.manifest)

    def verify(self, *extra, repo=None):
        self.update_review(0, self.review)
        self.dump(self.launches, self.evidence)
        more = [flag for path in self.review_paths[1:] for flag in ("--review-extra", path)]
        return self.check(self.review_paths[0], "--launches", self.launches, *more, *extra, repo=repo)


class PilotCheckCase(unittest.TestCase):
    def outcome(self, run, code, *phrases):
        output = run.stdout + run.stderr
        self.assertEqual(run.returncode, code, output)
        for phrase in phrases:
            self.assertIn(phrase, output)


class PilotCheck(PilotCheckCase):
    def test_valid_small_and_uneven_groups_with_both_item_labels(self):
        for counts in ((1,), (2, 5), (2, 7, 1, 9)):
            with self.subTest(counts=counts):
                fixture = Fixture(counts, two_reviews=len(counts) == 4)
                cards = [fixture.root / group["card"] for group in fixture.plan["groups"].values()
                         if "card" in group]
                self.outcome(fixture.check(*(["--split", *cards] if cards else [])), 0,
                             f"Pilot assignment checked for {sum(counts)} outcomes")
                fixture.deliver()
                self.outcome(fixture.verify(), 0, f"evidence for {sum(counts)} of {sum(counts)}",
                             fixture.head, "Release release: outside ancestry.")

    def test_source_omission_despite_matching_review_and_invented_item(self):
        fixture = Fixture((3,))
        fixture.items["4"] = "Invented master outcome."
        fixture.write_card(fixture.master, ("1", "2", "4"))
        fixture.plan["master"] = sha(fixture.master)
        fixture.plan["items"]["4"] = fixture.plan["items"].pop("3")
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.check(), 1, "Missing original item 3: Check original outcome 3.",
                     "Master item 4 is absent from the source inventory")

    def test_duplicate_missing_weakened_and_overlapping_assignment(self):
        fixture = Fixture((2, 2))
        child = fixture.root / "group-2.md"
        child.write_bytes((fixture.card_header(child) + "2. Check original outcome 2.\n"
                           "3. Weaken this outcome.\n").encode())
        fixture.plan["groups"]["group-2"]["owned"] = ["GROUP-1.txt"]
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.check(), 1, "Overlapping ownership", "Item 2 belongs to both",
                     "item 3 differs", "4. Check original outcome 4. | No owner.")
        child.write_bytes(child.read_bytes() + b"3. A duplicate.\n")
        self.outcome(fixture.check(), 2, "unique numbered outcome")
        fixture.plan["groups"]["group-2"]["owned"] = ["**/file"]
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.write_card(child, ("3", "4"))
        self.outcome(fixture.check(), 2, "no globs")

    def test_forbidden_paths_renames_and_waiver_ratchet(self):
        for source_owned, target_owned in ((True, True), (True, False), (False, True)):
            with self.subTest(source_owned=source_owned, target_owned=target_owned):
                fixture = Fixture()
                owned = fixture.plan["groups"]["group-1"]["owned"]
                if source_owned:
                    owned.append("baseline.txt")
                if target_owned:
                    owned.append("moved.txt")
                fixture.write_card(fixture.master, fixture.items)
                fixture.plan["master"] = sha(fixture.master)
                fixture.dump(fixture.manifest, fixture.plan)
                fixture.deliver(lambda repo: (repo / "baseline.txt").rename(repo / "moved.txt"))
                missing = "baseline.txt" if not source_owned else "moved.txt"
                self.outcome(fixture.verify(), int(not (source_owned and target_owned)),
                             *(("outside assigned ownership", missing) if not (source_owned and target_owned) else ()))
        fixture = Fixture()
        fixture.plan["groups"]["group-1"]["owned"] += ["waiver.json", "new-waiver.json"]
        fixture.plan["waivers"].append("new-waiver.json")
        fixture.write_card(fixture.master, fixture.items)
        fixture.plan["master"] = sha(fixture.master)
        fixture.dump(fixture.manifest, fixture.plan)
        def scope_violation(repo):
            (repo / "blocked.txt").write_text("forbidden", encoding="utf-8")
            (repo / "waiver.json").write_text('{"file.py": 13}', encoding="utf-8")
            (repo / "new-waiver.json").write_text('{"another.py": 1}', encoding="utf-8")
        fixture.deliver(scope_violation)
        self.outcome(fixture.verify(), 1, "forbidden path blocked.txt", "Waiver increased", "Waiver added")

    def test_pinned_base_and_destination(self):
        fixture = Fixture()
        fixture.deliver()
        fixture.plan["destination"] = "elsewhere"
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.verify(), 2, "Deliver to differs")
        fixture.plan["destination"] = "candidate"
        fixture.plan["base"] = fixture.head
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.verify(), 2, "Base differs")
        fixture.plan["base"] = fixture.base
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.git("switch", "-q", "release")
        fixture.git("switch", "-qc", "elsewhere")
        (fixture.repo / "elsewhere.txt").write_text("other", encoding="utf-8")
        fixture.commit("Elsewhere")
        self.outcome(fixture.verify(), 1, "outside the named local destination")

    def test_launch_evidence_and_independent_actual_review(self):
        fixture = Fixture()
        fixture.deliver()
        reviewer = fixture.evidence["reviewers"][0]
        reviewer["served_model"] = "SOL"
        self.outcome(fixture.verify(), 1, "did not meet the named qualification", "is not independent")
        reviewer["served_model"] = None
        fixture.review["served_model"] = "Opus"
        self.outcome(fixture.verify(), 1, "actual served identity is missing")
        reviewer["served_model"] = "claude-opus-5-5"
        reviewer["served_effort"] = "medium"
        self.outcome(fixture.verify(), 1, "served effort medium is below")
        reviewer["status"] = "unavailable"
        self.outcome(fixture.verify(), 1, "was unavailable")
        reviewer.update(status="served", served_effort="high")
        self.outcome(fixture.verify(), 0)

    def test_unexposed_effort_and_launcher_artifact(self):
        fixture = Fixture()
        fixture.plan["reviewers"][0].pop("effort")
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.deliver()
        reviewer = fixture.evidence["reviewers"][0]
        reviewer.pop("requested_effort")
        reviewer.pop("served_effort")
        raw = fixture.root / reviewer["receipt"]
        fixture.dump(raw, {"type": "result", "is_error": False, "session_id": reviewer["run_id"],
                           "modelUsage": {"claude-opus-5-5": {}}, "result": json.dumps(fixture.review)})
        reviewer["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 0)
        raw.write_text("changed launcher artifact", encoding="utf-8")
        self.outcome(fixture.verify(), 1, "original launcher artifact digest differs")

    def test_evidence_kinds_red_suite_and_candidate_drift(self):
        fixture = Fixture(app_walk=True)
        fixture.deliver()
        self.outcome(fixture.verify(), 0)
        row = fixture.review["results"][0]
        for kind in ("test", "read", "mounted_fixture"):
            row["kind"] = kind
            self.outcome(fixture.verify(), 1, "Requires app_walk")
        row["kind"] = "app_walk"
        row["red"]["log"] = row["log"]
        row["red"]["log_sha256"] = row["log_sha256"]
        self.outcome(fixture.verify(), 1, "base failed for a different reason")
        row["red"]["log"] = "red.log"
        row["red"]["log_sha256"] = sha(fixture.root / "red.log")
        suite = fixture.evidence["suite"]
        suite["completed"] = False
        self.outcome(fixture.verify(), 1, "Integrated suite is missing, stopped")
        suite["completed"] = True
        log = fixture.root / suite["log"]
        previous = log.read_bytes()
        log.write_bytes(b"interrupted before reaching the terminal summary\n")
        suite["log_sha256"] = sha(log)
        self.outcome(fixture.verify(), 1, "lacks the agreed terminal summary")
        log.write_bytes(previous)
        suite["log_sha256"] = sha(log)
        fixture.review["brief"] = "stale"
        self.outcome(fixture.verify(), 1, "does not match the original task")
        fixture.review["brief"] = sha(fixture.master)
        self.outcome(fixture.check("--launches", fixture.launches), 1, "Received: 0")
        (fixture.repo / "baseline.txt").write_text("dirty", encoding="utf-8")
        self.outcome(fixture.verify(), 1, "uncommitted path baseline.txt")
        fixture.commit("Change after review")
        self.outcome(fixture.verify(), 1, "does not match the current delivery")

    def test_release_ancestry_is_separate(self):
        fixture = Fixture()
        fixture.plan["release"] = "refs/heads/release"
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.deliver()
        fixture.review["release_claimed"] = True
        self.outcome(fixture.verify(), 1, "Release inclusion is open", "reviewed at the exact branch tip.",
                     "outside ancestry")
        fixture.git("switch", "-q", "release")
        fixture.git("merge", "--ff-only", "candidate")
        self.outcome(fixture.verify(), 0, "Release refs/heads/release: included.")

    def test_fresh_process_recovers_dirty_and_untracked_work(self):
        fixture = Fixture((1, 2))
        options = ("--events", fixture.events, "--group", "group-1")
        original = fixture.root / fixture.plan["groups"]["group-1"]["worktree"]
        self.outcome(fixture.check(*options, "--event", "assignment", repo=original), 0, "Recorded assignment")
        modified = original / "baseline.txt"
        extra = original / "local.bin"
        modified.write_bytes(b"modified original\r\n")
        fixture.git("add", "--", "baseline.txt", repo=original)
        extra.write_bytes(b"\0preserved\0")
        self.outcome(fixture.check(*options, "--event", "checkpoint", repo=original), 0, "Recorded checkpoint")
        modified.write_bytes(b"additional unstaged bytes")
        self.outcome(fixture.check(*options, "--event", "blocked", repo=original), 0, "Recorded blocked")
        extra.write_bytes(b"\0more preserved\0")
        event_bytes = fixture.events.read_bytes()
        before = (modified.read_bytes(), extra.read_bytes(), fixture.git("status", "--porcelain=v1", repo=original))
        self.outcome(fixture.check(*options, "--resume", repo=original), 1, "last event blocked",
                     "Worker return is missing", "Preserved baseline.txt", "Preserved local.bin",
                     "Changed since the last event: local.bin", "1. Check original outcome 1.")
        self.outcome(fixture.check(*options, "--event", "assignment", repo=original), 2, "unused, clean checkout")
        self.assertEqual(before, (modified.read_bytes(), extra.read_bytes(), fixture.git("status", "--porcelain=v1", repo=original)))
        self.assertEqual(event_bytes, fixture.events.read_bytes())

    def test_worker_footer_and_review_join_events(self):
        fixture = Fixture()
        events = ("--events", fixture.events)
        self.outcome(fixture.check(*events, "--event", "assignment"), 0)
        fixture.deliver()
        return_path = fixture.root / "group-1-return.md"
        original = return_path.read_bytes()
        unfinished = b"UNFINISHED_ITEMS:\r\n  - Warm Reopen paused.\r\n    Keep this indentation.\r\n"
        return_path.write_bytes(unfinished)
        fixture.evidence["builders"]["group-1"]["output_sha256"] = sha(return_path)
        review = fixture.verify(*events, "--event", "review")
        self.outcome(review, 1, "  - Warm Reopen paused.", "    Keep this indentation.", "Recorded review")
        raw_check = fixture.verify()
        output = subprocess.run(raw_check.args, capture_output=True).stdout
        self.assertIn(unfinished, output)
        self.assertNotIn(b"\r\r\n", output)
        self.assertEqual(return_path.read_bytes(), unfinished)
        return_path.write_bytes(original)
        fixture.evidence["builders"]["group-1"]["output_sha256"] = sha(return_path)
        self.outcome(fixture.verify(*events, "--event", "join"), 0, "Recorded join")
        self.outcome(fixture.check(*events, "--resume"), 0, "Recorded join and current worktree agree.")


if __name__ == "__main__":
    unittest.main()
