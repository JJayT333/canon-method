"""Compare predeclared observations with coordinator-held pilot evidence."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from check_task_git import local_evidence
from check_task_launcher import object_pairs, original_identity, parse_json


MODEL_ALIASES = {
    "sol": "gpt-6.2-sol",
    "astra": "gpt-6.2-astra",
    "opus": "claude-opus-5-5",
    "fable": "claude-fable-5-2",
    "carbon": "gemini-4-carbon-high",
}
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra")
KINDS = {"read", "test", "mounted_fixture", "app_walk"}


def json_object(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=object_pairs)
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object in {path}.")
    return value


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def model(value):
    if not nonempty(value):
        return None
    key = value.strip().casefold()
    key = MODEL_ALIASES.get(key, key)
    key = re.sub(r"-(?:\d{8}|\d{4}-\d{2}-\d{2})$", "", key)
    key = re.sub(r"^(claude-.+)-latest$", r"\1", key)
    key = re.sub(r"^(claude-[a-z]+-\d+)\.(\d+)$", r"\1-\2", key)
    return re.sub(r"^gpt-(\d+)-(\d+)-", r"gpt-\1.\2-", key)


def independence_key(value):
    name = model(value)
    if name and name.startswith("gemini-"):
        return re.sub(r"-(?:low|medium|high|xhigh)$", "", name)
    return name


def qualification(policy):
    name = model(policy.get("model"))
    if not name or not re.fullmatch(r"(?:gpt-|claude-|gemini-)[a-z0-9]+(?:[-.][a-z0-9]+)+", name):
        raise ValueError(f"Expected a named model, received {policy.get('model')!r}.")
    effort = policy.get("effort")
    if effort is not None and effort not in EFFORTS:
        raise ValueError(f"Unknown effort floor {effort!r} for {name}.")
    return name, effort


def launch_problems(repo, directory, label, receipt, policy, brief, revision, artifact, *, review=None, returned_path=None):
    if not isinstance(receipt, dict):
        yield f"{label}: missing actual launch evidence."
        return
    required, floor = qualification(policy)
    if receipt.get("status") == "unavailable":
        yield f"{label}: required model {required} was unavailable."
        return
    if receipt.get("status") != "served" or not all(
        nonempty(receipt.get(field)) for field in ("run_id", "launcher", "receipt")
    ):
        yield f"{label}: missing actual launcher session evidence."
    try:
        reference = evidence_path(repo, directory, receipt.get("receipt"), trusted_source=True)
        raw = reference.read_bytes()
        if receipt.get("receipt_sha256") != hashlib.sha256(raw).hexdigest():
            yield f"{label}: original launcher artifact digest differs."
        else:
            original = original_identity(reference, raw)
            if original.get("unavailable"):
                yield f"{label}: original launcher says the required model was unavailable."
                return
            yield from identity_problems(label, original, receipt, floor)
            if returned_path is not None:
                payload = original.get("result") or provider_result(repo, directory, receipt, original)
                yield from builder_payload_problems(label, original, artifact, returned_path, payload)
            if review is not None and not matching_verdict(original, artifact, review) and not matching_verdict(
                {"result": provider_result(repo, directory, receipt, original)}, None, review
            ):
                yield f"{label}: original launcher output does not bind this review to its actual run."
    except (ValueError, OSError, UnicodeError, TypeError) as error:
        # Parser errors can point into private raw text. Diagnostics name the
        # evidence class without including launcher contents.
        yield f"{label}: missing or unrecognized original launcher artifact ({type(error).__name__})."
    requested = model(receipt.get("requested_model"))
    served = model(receipt.get("served_model"))
    if requested != required:
        yield f"{label}: requested model {requested or 'missing'} differs from required {required}."
    if not served:
        yield f"{label}: actual served identity is missing for {required}."
    elif served != required:
        yield f"{label}: served model {served} did not meet the named qualification {required}."
    if floor is not None:
        for qualifier in ("requested", "served"):
            actual = receipt.get(f"{qualifier}_effort")
            if actual not in EFFORTS or EFFORTS.index(actual) < EFFORTS.index(floor):
                yield f"{label}: {qualifier} effort {actual or 'unproved'} is below the required {floor}."
    requested_effort = receipt.get("requested_effort")
    served_effort = receipt.get("served_effort")
    if (requested_effort in EFFORTS and served_effort in EFFORTS
            and EFFORTS.index(served_effort) < EFFORTS.index(requested_effort)):
        yield f"{label}: actual served effort was lower than the requested effort."
    if receipt.get("brief") != brief or receipt.get("revision") != revision:
        yield f"{label}: launch is bound to a different card or revision."
    if artifact is None or receipt.get("output_sha256") != artifact:
        yield f"{label}: launch is missing the matching return or review digest."


def matching_verdict(original, artifact, review):
    signed = original.get("output_sha256")
    if signed is not None:
        return artifact is not None and signed == artifact
    result = original.get("result")
    if not nonempty(result):
        return False
    text = result.strip().replace("\r\n", "\n")
    fence = re.fullmatch(r"```(?:json)?[ \t]*\n(.*)\n```", text, flags=re.S)
    try:
        return parse_json(fence[1] if fence else text) == review
    except (ValueError, TypeError):
        return False


def provider_result(repo, directory, receipt, identity):
    # Antigravity exposes model identity in transcript.jsonl and returns the
    # final response separately in its JSON launcher envelope.
    if identity.get("provider") != "antigravity" or not receipt.get("verdict_receipt"):
        return None
    artifact = evidence_path(repo, directory, receipt["verdict_receipt"], trusted_source=True)
    content = artifact.read_bytes()
    if hashlib.sha256(content).hexdigest() != receipt.get("verdict_receipt_sha256"):
        return None
    envelope = parse_json(content.decode("utf-8-sig"))
    if not isinstance(envelope, dict) or envelope.get("conversation_id") != identity["run_id"]:
        return None
    return envelope.get("response") if envelope.get("status") == "SUCCESS" else None


def identity_problems(label, original, normalized, floor):
    for field in ("run_id", "served_model", "served_effort", "requested_model",
                  "requested_effort", "revision", "brief", "access", "output_sha256"):
        actual = original.get(field)
        supplied = normalized.get(field)
        if field in {"served_model", "requested_model"}:
            actual, supplied = model(actual), model(supplied)
        if field in {"run_id", "served_model"} and not nonempty(actual):
            yield f"{label}: original launcher evidence lacks {field}."
        elif field == "served_effort" and actual is None and (floor is not None or supplied is not None):
            yield f"{label}: original launcher evidence leaves served effort unproved."
        elif actual is not None and actual != supplied and (supplied is not None or field != "access"):
            yield f"{label}: original launcher evidence contradicts {field}."


def evidence_path(repo, directory, value, *, trusted_source=False):
    if not nonempty(value):
        raise ValueError("Expected an external evidence file path.")
    location = local_evidence(repo, directory / Path(value))
    if not trusted_source and not location.is_relative_to(directory):
        raise ValueError(f"Evidence file is outside its coordinator folder: {location}.")
    return location


def worker_footer(body):
    headings = list(re.finditer(r"^(?:\*\*)?UNFINISHED_ITEMS:(?:\*\*)?[ \t]*(?P<inline>[^\r\n]*)", body, re.M))
    if len(headings) != 1:
        raise ValueError("Worker return needs exactly one UNFINISHED_ITEMS: footer.")
    heading = headings[0]
    semantic = (heading["inline"] + body[heading.end():]).replace("\r\n", "\n").strip("\n")
    if not semantic.strip():
        raise ValueError("Worker return has an empty unfinished-items footer.")
    return ("NONE" if semantic.strip() == "NONE" else semantic), body[heading.start():]


def worker_return(path):
    if not path.is_file():
        return None, f"Worker return is missing at {path}."
    raw = path.read_bytes()
    recorded = hashlib.sha256(raw).hexdigest()
    try:
        status, footer = worker_footer(raw.decode("utf-8-sig"))
    except ValueError as error:
        return recorded, str(error)
    return recorded, None if status == "NONE" else footer


def builder_payload_problems(label, original, returned_digest, path, payload):
    if not nonempty(payload):
        if not returned_digest or original.get("output_sha256") != returned_digest:
            yield f"{label}: actual builder output or a trusted host return digest is unproved."
        return
    try:
        status, footer = worker_footer(payload)
    except ValueError:
        yield f"{label}: actual builder output has no unambiguous unfinished-items footer."
        return
    if status != "NONE":
        yield f"{label}: actual builder reported unfinished work.\n{footer}"
    if not path.is_file():
        return
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != returned_digest:
        yield f"{label}: held builder return changed during verification."
        return
    try:
        stored, _ = worker_footer(raw.decode("utf-8-sig"))
    except ValueError:
        return
    if status != stored:
        yield f"{label}: held worker return contradicts the actual builder's unfinished-items footer."


def read_log(repo, directory, record):
    log = evidence_path(repo, directory, record.get("log"))
    raw = log.read_bytes()
    if record.get("log_sha256") != hashlib.sha256(raw).hexdigest():
        raise ValueError(f"Raw output differs from the recorded digest: {log}.")
    content = raw.decode("utf-8-sig")
    if not content.strip():
        raise ValueError(f"Raw observation is empty: {log}.")
    return content


def run_shape(record, expected, revision):
    return (isinstance(record, dict) and record.get("command") == expected
            and record.get("revision") == revision and record.get("completed") is True
            and type(record.get("exit")) is int)


def suite_problems(repo, directory, policy, record, revision):
    if not run_shape(record, policy["command"], revision):
        yield "Integrated suite is missing, stopped, stale, or used a different command."
        return
    failed, skipped = (record.get(field) for field in ("failed", "skipped"))
    if type(failed) is not int or type(skipped) is not int or min(failed, skipped) < 0:
        yield "Integrated suite needs nonnegative failure and skip counts."
        return
    try:
        content = read_log(repo, directory, record)
    except (ValueError, OSError, UnicodeError) as error:
        yield f"Integrated suite: {error}"
        return
    lines = [line for line in content.splitlines() if line.strip()]
    end = re.fullmatch(policy["terminal"], lines[-1]) if lines else None
    # The final runner line must contain the agreed counts. A partial log with
    # an asserted completed flag cannot be substituted for a completed run.
    if not end or end["failed"] != str(failed) or end["skipped"] != str(skipped):
        yield "Integrated suite output lacks the agreed terminal summary and counts."
    if record["exit"] != 0 or failed or skipped > policy.get("max_skipped", 0):
        yield f"Integrated suite: exit {record['exit']}, {failed} failed, {skipped} skipped."


def reconciliation_problems(review, inventory_digest, items, source_coverage):
    proof = review.get("reconciliation")
    if not isinstance(proof, dict) or proof.get("inventory") != inventory_digest:
        yield "The reviewer did not reconcile this independent source inventory."
        return
    for direction in ("source_to_master", "master_to_source"):
        observations = proof.get(direction)
        if not isinstance(observations, dict):
            yield f"Missing reviewer reconciliation {direction}."
            continue
        for item in items:
            if not nonempty(observations.get(item)):
                yield f"Item {item} needs a reviewer judgment for {direction}."
        for item in observations.keys() - items.keys():
            yield f"Reviewer reconciliation {direction} names unknown item {item}."
    findings = proof.get("findings")
    if not isinstance(findings, list) or not all(nonempty(row) for row in findings):
        yield "The source reconciliation needs a findings list."
        return
    yield from findings
    yield from source_coverage.review_problems(proof)


def item_problems(repo, directory, plan, review, items, revision, reviewer_run, walks, receipt_directory):
    labels = {f"{number}. {outcome}": number for number, outcome in items.items()}
    for result in review["results"]:
        if result.get("status") != "passed":
            continue
        label = result["item"]
        item = labels.get(label, label)
        required = plan["items"][item]
        title = f"{item}. {items[item]}"
        kind = required["kind"]
        if result.get("kind") != kind or result.get("expected") != required["expected"]:
            yield f"{title} | Requires {kind} and the originally agreed expectation."
        if kind == "app_walk":
            if result.get("entry") != required["entry"]:
                yield f"{title} | App walk must start at {required['entry']}."
            for reason in app_walk_problems(repo, receipt_directory, title, item, required, result,
                                            revision, reviewer_run, walks.get(item)):
                yield reason
        try:
            log_content = read_log(repo, directory, result)
        except (ValueError, OSError, UnicodeError) as error:
            yield f"{title} | {error}"
        else:
            if kind in {"test", "mounted_fixture"} and not matches_run(log_content, item, required, result, revision):
                yield f"{title} | Original runner output does not establish a completed {kind} on this revision."
        if required.get("preservation"):
            if (result.get("preservation_expected") != required["preservation"]
                    or not nonempty(result.get("preservation_observed"))):
                yield f"{title} | Missing the required preservation observation."
        if "red" in required:
            red, policy = result.get("red"), required["red"]
            if not run_shape(red, policy["command"], plan["base"]) or red["exit"] <= 0:
                yield f"{title} | Missing a failing reproduction on the pinned base."
                continue
            try:
                if policy["failure"] not in read_log(repo, directory, red):
                    yield f"{title} | The base failed for a different reason."
            except (ValueError, OSError, UnicodeError) as error:
                yield f"{title} | Base reproduction: {error}"


def matches_run(content, item, policy, result, revision):
    try:
        observed = parse_json(content)
    except (ValueError, TypeError):
        return False
    return (run_shape(observed, policy["command"], revision) and observed["exit"] == 0
            and type(observed.get("failed")) is int and observed["failed"] == 0
            and observed.get("kind") == policy["kind"] and observed.get("item") == item
            and observed.get("expected") == policy["expected"] and observed.get("observed") == result["observed"]
            and (policy["kind"] != "mounted_fixture" or nonempty(observed.get("fixture"))))


def app_walk_problems(repo, directory, title, item, policy, result, revision, reviewer_run, reference):
    label = f"{title} | App walk"
    if not isinstance(reference, dict) or not nonempty(reviewer_run):
        yield f"{label} needs an independent walk-runner artifact."
        return
    try:
        source = evidence_path(repo, directory, reference.get("artifact"))
        content = source.read_bytes()
        actual_hash = hashlib.sha256(content).hexdigest()
        if actual_hash != reference.get("sha256") or actual_hash != result.get("log_sha256"):
            yield f"{label} artifact digest disagrees with the original runner or reviewed output."
            return
        observed = json.loads(content.decode("utf-8-sig"), object_pairs_hook=object_pairs)
        if not isinstance(observed, dict):
            raise ValueError("Expected a walk-runner object.")
        started = datetime.fromisoformat(observed["started_at"])
        completed = datetime.fromisoformat(observed["completed_at"])
    except (ValueError, OSError, UnicodeError, TypeError, KeyError):
        yield f"{label} lacks a structured, completed walk-runner observation."
        return
    expected = {
        "kind": "app_walk", "status": "completed", "item": item, "revision": revision,
        "reviewer_run_id": reviewer_run, "entry": policy["entry"],
        "expected": policy["expected"], "observed": result["observed"], "action": result["check"],
    }
    for key, value in expected.items():
        if observed.get(key) != value:
            yield f"{label} runner artifact contradicts {key}."
    fields = ("runner", "application", "application_run_id")
    if not all(nonempty(observed.get(key)) for key in fields):
        yield f"{label} needs the actual application and runner identity."
    if policy.get("application") and observed.get("application") != policy["application"]:
        yield f"{label} ran against a different application."
    if started.tzinfo is None or completed.tzinfo is None or completed < started:
        yield f"{label} runner timestamps do not establish start and completion."
