"""Replay the first independent reviews' public-command counterexamples."""

import json
import subprocess
import sys

from test_check_task_pilot import Fixture, PilotCheckCase, SCRIPT, sha


class PilotReviewCheck(PilotCheckCase):
    def test_omission_from_master_and_inventory_and_outside_scope_judgment(self):
        fixture = Fixture()
        fixture.source.write_text("1. Check original outcome 1.\n2. Preserve the inbox.\n", encoding="utf-8")
        source = fixture.inventory_data["sources"]["request"]
        source["sha256"] = sha(fixture.source)
        fixture.dump(fixture.inventory, fixture.inventory_data)
        fixture.pin_inventory()
        self.outcome(fixture.check(), 1, "Unassigned original source request line 2: 2. Preserve the inbox.")
        source["dispositions"] = {
            "2": {"status": "excluded", "reason": "Owned by the separate Inbox task.",
                  "authority": "the owner assigned Inbox to another task."},
        }
        fixture.dump(fixture.inventory, fixture.inventory_data)
        fixture.pin_inventory()
        fixture.deliver()
        fixture.review["reconciliation"]["inventory"] = sha(fixture.inventory)
        self.outcome(fixture.verify(), 1, "Reviewer source judgment missing for request line 2.")
        fixture.review["reconciliation"]["source_segments"] = {"request": {
            "2": {"status": "excluded", "items": [], "reason": "Separate authorized assignment covers Inbox."},
        }}
        self.outcome(fixture.verify(), 0)
        fixture.review["reconciliation"]["source_segments"]["request"]["2"]["status"] = "context"
        self.outcome(fixture.verify(), 1, "Reviewer source judgment differs")

    def test_forbidden_declaration_and_missing_interface_consumer(self):
        fixture = Fixture((1, 2))
        child = fixture.root / "group-1.md"
        child.write_bytes(child.read_bytes().replace(b'Forbidden files: []', b'Forbidden files: ["group-1.txt"]'))
        self.outcome(fixture.check(), 1, "Forbidden files lists group-1.txt outside the pilot contract")
        fixture.write_card(child, ("1",))
        fixture.plan["interfaces"] = {"group-1.txt": {
            "consumers": ["missing.ts"], "observation": "A claimed dependency.",
        }}
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.check(), 1, "consumer missing.ts is absent at base and has no owner.")

    def test_waiver_pairing_accepts_two_reduced_limits(self):
        fixture = Fixture(waiver=[10, 5])
        fixture.plan["groups"]["group-1"]["owned"].append("waiver.json")
        fixture.write_card(fixture.master, fixture.items)
        fixture.plan["master"] = sha(fixture.master)
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.deliver(lambda repo: fixture.dump(repo / "waiver.json", [4, 9]))
        self.outcome(fixture.verify(), 0)

    def test_contradictory_and_non_launcher_raw_artifacts(self):
        fixture = Fixture()
        fixture.deliver()
        reviewer = fixture.evidence["reviewers"][0]
        raw = fixture.root / reviewer["receipt"]
        fixture.dump(raw, {"schema": "canon.launch/v1", "status": "served", "run_id": reviewer["run_id"],
                           "served_model": "gpt-6.2-sol", "served_effort": "low", "revision": fixture.base})
        reviewer["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 1, "contradicts served_model", "contradicts served_effort",
                     "contradicts revision")
        reviewer["receipt"] = "observation.log"
        reviewer["receipt_sha256"] = sha(fixture.root / reviewer["receipt"])
        self.outcome(fixture.verify(), 1, "unrecognized original launcher artifact")

    def test_actual_codex_builder_footer_binds_the_held_return(self):
        fixture = Fixture()
        fixture.deliver()
        receipt = fixture.evidence["builders"]["group-1"]
        raw = fixture.root / receipt["receipt"]
        native = "\r\n".join((
            "OpenAI Codex v1", "--------", "workdir: C:/disposable", "provider: openai",
            "model: gpt-6.2-sol", "session id: group-1", "reasoning effort: high",
            "sandbox: workspace-write", "--------", "codex",
        )) + "\r\n"
        footer = b"UNFINISHED_ITEMS:\r\nThe reader still cannot reopen.\r\n"
        raw.write_bytes(native.encode() + footer + b"tokens used\r\n256\r\n")
        receipt["receipt_sha256"] = sha(raw)
        result = fixture.verify()
        self.outcome(result, 1, "actual builder reported unfinished work", "held worker return contradicts")
        output = subprocess.run(result.args, capture_output=True).stdout
        self.assertIn(footer, output)
        self.assertNotIn(b"\r\r\n", output)
        warning = (b"2026-12-05T11:10:28.652731Z  WARN codex_mcp::rmcp_client: "
                   b"failed to initialize MCP client during shutdown: fixture\r\n")
        raw.write_bytes(native.encode() + b"UNFINISHED_ITEMS: NONE\r\n" + warning + b"tokens used\r\n256\r\n")
        receipt["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 0)
        raw.write_bytes(native.encode())
        receipt["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 1, "actual builder output or a trusted host return digest is unproved")

    def test_request_only_receipt_and_waiver_deletion(self):
        fixture = Fixture()
        fixture.plan["groups"]["group-1"]["owned"].append("waiver.json")
        fixture.write_card(fixture.master, fixture.items)
        fixture.plan["master"] = sha(fixture.master)
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.deliver(lambda repo: (repo / "waiver.json").unlink())
        self.outcome(fixture.verify(), 1, "Waiver removed: waiver.json.")
        receipt = fixture.evidence["builders"]["group-1"]
        raw = fixture.root / receipt["receipt"]
        fixture.dump(raw, {"run_id": "group-1", "model": "gpt-6.2-sol", "output_sha256": receipt["output_sha256"]})
        receipt["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 1, "unrecognized original launcher artifact")
        fixture.dump(raw, {"schema": "canon.launch/v1", "status": "unavailable", "run_id": "group-1"})
        receipt["receipt_sha256"] = sha(raw)
        self.outcome(fixture.verify(), 1, "original launcher says the required model was unavailable")

    def test_declared_test_needs_completed_output_on_exact_revision(self):
        fixture = Fixture()
        fixture.plan["items"]["1"].update(kind="test", command="Run the disposable outcome test.")
        fixture.dump(fixture.manifest, fixture.plan)
        fixture.deliver()
        self.outcome(fixture.verify(), 0)
        item = fixture.review["results"][0]
        log = fixture.root / item["log"]
        raw = json.loads(log.read_text(encoding="utf-8"))
        raw["revision"] = fixture.base
        fixture.dump(log, raw)
        item["log_sha256"] = sha(log)
        self.outcome(fixture.verify(), 1, "does not establish a completed test on this revision")
        raw.update(revision=fixture.head, exit=1, failed=1)
        fixture.dump(log, raw)
        item["log_sha256"] = sha(log)
        self.outcome(fixture.verify(), 1, "does not establish a completed test on this revision")

    def test_explicit_original_proof_kind_cannot_be_weakened(self):
        fixture = Fixture()
        line = "1. [app_walk] Check original outcome 1."
        fixture.source.write_text(line + "\n", encoding="utf-8")
        fixture.inventory_data["sources"]["request"]["sha256"] = sha(fixture.source)
        fixture.dump(fixture.inventory, fixture.inventory_data)
        fixture.pin_inventory()
        self.outcome(fixture.check(), 1, "Source item 1 requires app_walk proof.")

    def test_pinned_assignment_cannot_be_empty_or_at_wrong_base(self):
        fixture = Fixture()
        fixture.events.touch()
        fixture.deliver(omit_assignment=True)
        self.outcome(fixture.verify(), 1, "Pinned event record is empty", "exactly one assignment is required")
        grouped = Fixture((1, 1))
        wrong = grouped.root / grouped.plan["groups"]["group-2"]["worktree"]
        grouped.git("commit", "--allow-empty", "-qm", "Wrong starting commit", repo=wrong)
        cards = [grouped.root / group["card"] for group in grouped.plan["groups"].values()]
        self.outcome(grouped.check("--split", *cards), 1, "group-2: original worktree HEAD", "agreed base")

    def test_split_preflight_preserves_unclaimed_return_and_accepts_associated_return(self):
        fixture = Fixture((1, 1))
        group = fixture.plan["groups"]["group-1"]
        original = fixture.root / group["worktree"]
        report = fixture.root / group["return"]
        cards = [fixture.root / row["card"] for row in fixture.plan["groups"].values()]
        footer = b"Unclaimed preserved text.\nUNFINISHED_ITEMS:\nNONE\n"
        report.write_bytes(footer)
        self.outcome(fixture.check("--split", *cards), 1, "existing worker return has no assignment")
        self.outcome(fixture.check("--group", "group-1", "--event", "assignment", repo=original), 2,
                     "unused, clean checkout")
        self.assertEqual(report.read_bytes(), footer)

        associated = Fixture((1, 1))
        group = associated.plan["groups"]["group-1"]
        original = associated.root / group["worktree"]
        cards = [associated.root / row["card"] for row in associated.plan["groups"].values()]
        self.outcome(associated.check("--group", "group-1", "--event", "assignment", repo=original), 0)
        (associated.root / group["return"]).write_bytes(footer)
        self.outcome(associated.check("--split", *cards), 0, "Pilot assignment checked")
        self.outcome(associated.check("--group", "group-1", "--resume", repo=original), 1,
                     "last event assignment", "return changed since the last event")

    def test_assigned_ignored_file_is_preserved_while_unowned_cache_is_ignored(self):
        fixture = Fixture()
        fixture.plan["groups"]["group-1"]["owned"].append("assigned.cache")
        fixture.write_card(fixture.master, fixture.items)
        fixture.plan["master"] = sha(fixture.master)
        fixture.dump(fixture.manifest, fixture.plan)
        self.outcome(fixture.check("--event", "assignment"), 0)
        (fixture.repo / "assigned.cache").write_bytes(b"assigned interrupted bytes")
        (fixture.repo / "incidental.cache").write_bytes(b"unowned generated data")
        self.outcome(fixture.check("--event", "checkpoint"), 0)
        current = fixture.check("--resume")
        self.outcome(current, 1, "Preserved assigned.cache")
        self.assertNotIn("incidental.cache", current.stdout)
        self.assertIn(sha(fixture.repo / "assigned.cache"), current.stdout)

    def test_distinct_actual_runs_and_second_review_disagreement(self):
        fixture = Fixture((1, 1), two_reviews=True)
        fixture.deliver()
        self.outcome(fixture.verify(), 0)
        second = json.loads(fixture.review_paths[1].read_text(encoding="utf-8"))
        second["results"][0]["status"] = "failed"
        second["results"][0]["observed"] = "The second review found a failed observation."
        fixture.update_review(1, second)
        self.outcome(fixture.verify(), 1, "second review found a failed observation")
        fixture.update_review(1, fixture.review)
        fixture.evidence["reviewers"][1]["receipt"] = fixture.evidence["reviewers"][0]["receipt"]
        fixture.evidence["reviewers"][1]["receipt_sha256"] = fixture.evidence["reviewers"][0]["receipt_sha256"]
        self.outcome(fixture.verify(), 1, "contradicts run_id")
        fixture.evidence["reviewers"][0]["receipt"] = fixture.review_paths[0].name
        fixture.evidence["reviewers"][0]["receipt_sha256"] = sha(fixture.review_paths[0])
        self.outcome(fixture.verify(), 1, "unrecognized original launcher artifact")

    def test_dated_aliases_and_windows_paths_are_pure_checks(self):
        sys.path.insert(0, str(SCRIPT.parent))
        from check_task_evidence import model
        from check_task_git import no_j_drive

        self.assertEqual(model("Opus"), model("claude-opus-5.5-2026-11-27"))
        self.assertEqual(model("claude-opus-5-5"), model("claude-opus-5-5-20261127"))
        for opaque in ("J:report.txt", "j:/file", r"\\?\J:\file", r"\\host\J$\file", r"\\.\Volume"):
            with self.subTest(opaque=opaque), self.assertRaises(ValueError):
                no_j_drive(opaque)
        no_j_drive(r"C:\t\pilot")

    def test_walk_artifact_cannot_be_replaced_with_unit_text_or_empty_observation(self):
        fixture = Fixture(app_walk=True)
        fixture.deliver()
        self.outcome(fixture.verify(), 0)
        row = fixture.review["results"][0]
        artifact = fixture.root / row["log"]
        artifact.write_text("Unit fixture only; the app never started.", encoding="utf-8")
        row["log_sha256"] = sha(artifact)
        fixture.evidence["walks"]["Opus"]["1"]["sha256"] = sha(artifact)
        self.outcome(fixture.verify(), 1, "lacks a structured, completed walk-runner observation")
        artifact.write_bytes(b"")
        row["log_sha256"] = sha(artifact)
        fixture.evidence["walks"]["Opus"]["1"]["sha256"] = sha(artifact)
        self.outcome(fixture.verify(), 1, "Raw observation is empty")

    def test_dirty_original_worktree_stays_open_through_join(self):
        fixture = Fixture((1, 2))
        original = fixture.root / fixture.plan["groups"]["group-1"]["worktree"]
        options = ("--events", fixture.events, "--group", "group-1")
        self.outcome(fixture.check(*options, "--event", "assignment", repo=original), 0)
        fixture.deliver()
        stranded = original / "stranded.bin"
        tracked = original / "baseline.txt"
        stranded.write_bytes(b"preserve untracked")
        tracked.write_bytes(b"preserve dirty")
        self.outcome(fixture.check(*options, "--event", "checkpoint", repo=original), 0)
        before = (stranded.read_bytes(), tracked.read_bytes(), fixture.events.read_bytes())
        self.outcome(fixture.verify(), 1, "original worktree", "stranded.bin", "baseline.txt")
        self.outcome(fixture.verify(*options, "--event", "join"), 2, "Join remains open")
        self.outcome(fixture.verify("--events", fixture.events), 1, "preserves dirty path stranded.bin")
        self.assertEqual(before, (stranded.read_bytes(), tracked.read_bytes(), fixture.events.read_bytes()))

    def test_checkpoint_can_close_after_actual_dirty_bytes_reconcile(self):
        fixture = Fixture((1, 2))
        original = fixture.root / fixture.plan["groups"]["group-1"]["worktree"]
        options = ("--events", fixture.events, "--group", "group-1")
        self.outcome(fixture.check(*options, "--event", "assignment", repo=original), 0)
        (original / "group-1.txt").write_text("The delivered outcome.", encoding="utf-8")
        self.outcome(fixture.check(*options, "--event", "checkpoint", repo=original), 0)
        fixture.deliver()
        self.outcome(fixture.verify(), 1, "record the clean return")
        self.outcome(fixture.verify("--events", fixture.events), 1, "record the clean return")
        empty = fixture.root / "alternate-events.jsonl"
        empty.touch()
        self.outcome(fixture.verify("--events", empty), 2, "event record pinned by the pilot contract")
        self.outcome(fixture.check(*options, "--event", "checkpoint", repo=original), 2,
                     "dirty paths' disposition")
        self.outcome(fixture.check(*options, "--event", "checkpoint",
                                   "--note", "The formerly untracked bytes were included in the builder commit.",
                                   repo=original), 0)
        self.outcome(fixture.verify(*options, "--event", "join"), 0, "Recorded join")
        self.outcome(fixture.check(*options, "--resume"), 0, "Recorded join and current worktree agree.")
        (original / "later.txt").write_bytes(b"still on original")
        self.outcome(fixture.check(*options, "--resume"), 1, "original worktree", "later.txt")

    def test_reviewed_ancestor_and_advanced_destination_are_distinguished(self):
        fixture = Fixture((1, 1))
        fixture.deliver()
        (fixture.repo / "group-1.txt").write_text("Regressed after the review.", encoding="utf-8")
        fixture.commit("Later revision")
        advanced = fixture.git("rev-parse", "HEAD").strip()
        observed = fixture.root / "reviewed-checkout"
        fixture.git("worktree", "add", "-q", "--detach", str(observed), fixture.head)
        self.outcome(fixture.verify(repo=observed), 0, f"Delivery {fixture.head}",
                     "reviewed revision included as an ancestor", f"Current destination tip {advanced}")
