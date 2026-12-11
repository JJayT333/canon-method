"""Exercise the same command Canon uses to close a task."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "check_task.py"


class CompletionCheck(unittest.TestCase):
    def setUp(self):
        # Keep the disposable fixture available for replay after the run.
        self.root = Path(tempfile.mkdtemp(prefix="canon-card-test-"))
        self.brief = self.root / "task.md"
        self.file = self.root / "delivery.txt"
        self.review = self.root / "review.json"
        self.brief.write_text("Scope: Intake\nBuilder: Sol\nReviewer: Opus\nDeliver to: Local file\n"
                              "## Done when\n1. Accept the folder.\n2. Preserve the TIFF.\n", encoding="utf-8")
        self.file.write_bytes(b"delivered")
        self.data = {
            "brief": self.run_check(self.brief).stdout.strip(),
            "revision": hashlib.sha256(self.file.read_bytes()).hexdigest(),
            "results": [
                {"item": i, "status": "passed", "check": "Drop the mixed folder.",
                 "observed": "Both names appeared in intake."}
                for i in ("1", "2")
            ],
            "remaining": [],
        }

    def run_check(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def verify(self, *delivery):
        self.review.write_text(json.dumps(self.data), encoding="utf-8")
        return self.run_check(self.brief, self.review, *(delivery or ("--file", self.file)))

    def test_exact_file_and_complete_review(self):
        self.assertEqual(self.verify().returncode, 0)

    def test_full_card_wording_and_numeric_ids_identify_the_same_item(self):
        self.data["results"][0]["item"] = "1. Accept the folder."
        result = self.verify()
        self.assertEqual(result.returncode, 0)
        self.assertIn("Review evidence for 2 of 2", result.stdout)
        self.data["results"][1]["item"] = "1"
        self.assertEqual(self.verify().returncode, 2)
        self.data["results"][1]["item"] = "2. Ignore the TIFF."
        self.assertEqual(self.verify().returncode, 2)

    def test_missing_finding_is_named_before_passes(self):
        self.data["results"].pop()
        result = self.verify()
        self.assertEqual(result.returncode, 1)
        self.assertLess(result.stdout.index("2. Preserve the TIFF. | No review"), result.stdout.index("Delivery "))

    def test_stale_task_and_delivery(self):
        self.file.write_bytes(b"later")
        self.brief.write_bytes(self.brief.read_bytes() + b"3. Cancel safely.\n")
        result = self.verify()
        self.assertEqual(result.returncode, 1)
        for phrase in ("original task", "current delivery", "Cancel safely"):
            self.assertIn(phrase, result.stdout)
        self.assertNotIn("Review evidence for", result.stdout)
        self.assertNotIn("Both names appeared", result.stdout)

    def test_unrun_open_and_unsupported_pass(self):
        self.data["results"][0]["status"] = "unrun"
        self.data["results"][1]["observed"] = ""
        self.data["remaining"] = ["Integrated suite stopped early."]
        result = self.verify()
        self.assertEqual(result.returncode, 1)
        for phrase in ("unrun", "Missing replay", "stopped early"):
            self.assertIn(phrase, result.stdout)

    def test_duplicate_result_is_invalid(self):
        self.data["results"].append(self.data["results"][0])
        self.assertEqual(self.verify().returncode, 2)

    def test_missing_scope_or_same_model_rejected_before_dispatch(self):
        original = self.brief.read_text(encoding="utf-8")
        for altered in (original.replace("Scope:", "Other:"), original.replace("Reviewer: Opus", "Reviewer: SOL")):
            self.brief.write_text(altered, encoding="utf-8")
            self.assertEqual(self.run_check(self.brief).returncode, 2)

    def test_three_groups_of_four_match_master_and_reject_drift(self):
        header = self.brief.read_text(encoding="utf-8").split("## Done when")[0] + "## Done when\n"
        rows = [f"{n}. Prove original outcome {n}.\n" for n in range(1, 13)]
        self.brief.write_text(header + "".join(rows), encoding="utf-8")
        cards = []
        for start in (0, 4, 8):
            card = self.root / f"group-{start}.md"
            card.write_text(header + "".join(rows[start:start + 4]), encoding="utf-8")
            cards.append(card)
        self.assertEqual(self.run_check(self.brief, "--split", *cards).returncode, 0)
        cards[-1].write_text(header + "".join(rows[7:10]) + "11. Watered down.\n", encoding="utf-8")
        result = self.run_check(self.brief, "--split", *cards)
        self.assertEqual(result.returncode, 1)
        for phrase in ("Item 8 belongs to both", "item 11 differs", "12. Prove original outcome 12. | No owner."):
            self.assertIn(phrase, result.stdout)

    def test_git_delivery_requires_clean_reviewed_commit(self):
        repo = self.root / "repo"
        repo.mkdir()
        def git(*args):
            # Closed input and its own error pipe: the test must not depend on the handles pytest leaves behind.
            return subprocess.check_output(["git", "-C", str(repo), *args], text=True,
                                           stdin=subprocess.DEVNULL, stderr=subprocess.PIPE).strip()

        git("init", "-q")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
            "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Fixture")
        self.data["revision"] = git("rev-parse", "HEAD")
        refused = self.verify("--repo", repo)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("Git delivery requires --pilot", refused.stderr)
        self.assertEqual(self.verify("--repo", repo, "--card-only").returncode, 0)
        (repo / "later.txt").write_text("unreviewed", encoding="utf-8")
        result = self.verify("--repo", repo, "--card-only")
        self.assertEqual(result.returncode, 1)
        self.assertIn("uncommitted", result.stdout)


if __name__ == "__main__":
    unittest.main()
