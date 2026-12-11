"""Reconcile the raw request with inventory, master, and independent review."""

import hashlib
import re

from check_task_evidence import evidence_path, nonempty


NUMBERED = re.compile(r"^\s*(?:[-*+]\s+)?(?:\*\*)?(\d+(?:\.\d+)*)(?:[.)]|\s*\|)\s+")
PROOF = re.compile(r"^\s*\[(read|test|mounted_fixture|app_walk)\]")
DISPOSITIONS = {"context", "excluded", "deferred"}


class SourceCoverage:
    def __init__(self, repo, directory, inventory, items, cards, proof_policy):
        self.problems = []
        self.needs_judgment = {}
        self.segments = {}
        if not nonempty(inventory.get("prepared_by")):
            self.problems.append("Name the person or desk that inventoried the original request.")
        sources = {}
        for label, source in inventory["sources"].items():
            path = evidence_path(repo, directory, source["file"], trusted_source=True)
            if path in cards:
                self.problems.append(f"Original source {label} points to a Canon card instead of the request.")
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != source["sha256"]:
                self.problems.append(f"Original source changed since inventory: {label}.")
            sources[label] = raw.decode("utf-8-sig").splitlines()

        original = {}
        covered = {}
        for row in inventory["outcomes"]:
            item, cited, source, quote = row["item"], row["line"], row["source"], row["quote"]
            lines = sources.get(source, [])
            if (type(cited) is not int or not 1 <= cited <= len(lines)
                    or not nonempty(quote) or quote not in lines[cited - 1]):
                self.problems.append(f"Source item {item} needs an exact quotation at its cited line.")
            else:
                line = lines[cited - 1]
                numbered = NUMBERED.match(line)
                marker = PROOF.match(line[numbered.end():] if numbered else line)
                original_kind = marker[1] if marker else row.get("kind")
                policy = proof_policy.get(item, {})
                if original_kind and policy.get("kind") != original_kind:
                    self.problems.append(f"Source item {item} requires {original_kind} proof.")
                if "expected" in row and row["expected"] != policy.get("expected"):
                    self.problems.append(f"Source item {item} has a different original expected result.")
                covered.setdefault((source, cited), []).append(row)
            if item in original:
                self.problems.append(f"Duplicate item {item} in the original source inventory.")
            original[item] = row["outcome"]
            if item not in items:
                self.problems.append(f"Missing original item {item}: {row['outcome']} [{source} line {cited}].")
            elif row["outcome"] != items[item]:
                self.problems.append(f"Master changed original item {item}: {row['outcome']}.")
        for item in items.keys() - original.keys():
            self.problems.append(f"Master item {item} is absent from the source inventory: {items[item]}.")
        for label, lines in sources.items():
            self.reconcile_lines(label, lines, covered, inventory["sources"][label].get("dispositions", {}))

    def reconcile_lines(self, label, lines, covered, dispositions):
        nonblank = {str(number): line for number, line in enumerate(lines, 1) if line.strip()}
        for number in dispositions.keys() - nonblank.keys():
            self.problems.append(f"{label} line {number}: disposition cites an absent source segment.")
        for number, line in nonblank.items():
            found = covered.get((label, int(number)), [])
            listed = NUMBERED.match(line)
            display = f"{label} line {number}"
            status = "mapped"
            if not found:
                disposition = dispositions.get(number, {})
                status = disposition.get("status")
                if (status not in DISPOSITIONS or not nonempty(disposition.get("reason"))
                        or (listed and status == "context")
                        or (status in {"excluded", "deferred"} and not nonempty(disposition.get("authority")))):
                    self.problems.append(f"Unassigned original source {display}: {line.strip()}")
                    continue
            elif number in dispositions:
                self.problems.append(f"{display}: an assigned source segment also has a disposition.")
            # Existing per-item reconciliation covers a whole line if the
            # agreed wording and exact quotation both contain its full text.
            wording = (line[listed.end():] if listed else line).strip()
            complete_quote = len(found) == 1 and found[0]["outcome"] == wording and (
                found[0]["quote"] in {wording, line.strip()}
            )
            key = label, number
            self.segments[key] = status, {row["item"] for row in found}
            if not complete_quote:
                self.needs_judgment[key] = status

    def review_problems(self, proof):
        decisions = proof.get("source_segments", {})
        if not isinstance(decisions, dict) or not all(isinstance(rows, dict) for rows in decisions.values()):
            yield "Reviewer source segments must be grouped by source and line."
            return
        received = {(label, number): decision for label, rows in decisions.items()
                    for number, decision in rows.items()}
        for key in self.needs_judgment.keys() - received.keys():
            label, number = key
            yield f"Reviewer source judgment missing for {label} line {number}."
        for key, decision in received.items():
            label, number = key
            if key not in self.segments:
                yield f"Reviewer source judgment cites unknown {label} line {number}."
                continue
            status, mapped = self.segments[key]
            if (not isinstance(decision, dict) or decision.get("status") != status
                    or not isinstance(decision.get("items"), list) or set(decision["items"]) != mapped
                    or len(decision["items"]) != len(mapped) or not nonempty(decision.get("reason"))):
                yield f"Reviewer source judgment differs from the mapping or disposition of {label} line {number}."
