"""Read actual identity from supported launcher artifacts without printing them."""

import json
import re


CODEX_SHUTDOWN_WARNING = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s+WARN\s+codex_mcp::rmcp_client: "
    r"failed to initialize MCP client during shutdown(?:\b.*)?"
)


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate evidence field {key!r}.")
        result[key] = value
    return result


def parse_json(content):
    return json.loads(content, object_pairs_hook=object_pairs)


def codex_identity(raw_lines):
    lines = [line.rstrip("\r\n") for line in raw_lines]
    for index, line in enumerate(lines[:80]):
        if not re.fullmatch(r"OpenAI Codex v\S+", line.strip()):
            continue
        if lines[index + 1:index + 2] != ["--------"]:
            break
        header = {}
        for closing, field in enumerate(lines[index + 2:], index + 2):
            if field == "--------":
                if {"model", "session id", "provider", "workdir"} <= header.keys():
                    return {
                        "run_id": header["session id"],
                        "served_model": header["model"],
                        "served_effort": header.get("reasoning effort"),
                        "result": codex_result(raw_lines[closing + 1:]),
                        "access": "read_only" if header.get("sandbox") == "read-only" else (
                            "writable" if header.get("sandbox") in {"workspace-write", "danger-full-access"} else None
                        ),
                    }
                break
            key, separator, value = field.partition(": ")
            if not separator or key in header:
                break
            header[key] = value
        break
    return None


def codex_result(raw_lines):
    lines = [line.rstrip("\r\n") for line in raw_lines]
    if "tokens used" not in lines:
        return None
    end = len(lines) - 1 - lines[::-1].index("tokens used")
    start = next((i for i in range(end - 1, -1, -1) if lines[i] == "codex"), None)
    if start is None:
        return None
    while end > start + 1 and CODEX_SHUTDOWN_WARNING.fullmatch(lines[end - 1]):
        end -= 1
    return "".join(raw_lines[start + 1:end])


def claude_identity(document):
    if document.get("type") != "result" or document.get("is_error") is not False:
        return None
    usage = document.get("modelUsage")
    if not isinstance(usage, dict) or len(usage) != 1:
        return None
    return {"run_id": document.get("session_id"), "served_model": next(iter(usage)),
            "result": document.get("result")}


def host_identity(document):
    if document.get("schema") != "canon.launch/v1" or "run_id" not in document:
        return None
    if document.get("status") == "unavailable":
        return {"unavailable": True}
    if document.get("status") != "served" or not document.get("served_model"):
        return None
    fields = ("run_id", "served_model", "served_effort", "requested_model", "requested_effort",
              "revision", "brief", "access", "output_sha256")
    return {field: document[field] for field in fields if field in document}


def antigravity_identity(path, lines):
    parent = path.parent
    if (path.name.casefold() != "transcript.jsonl" or parent.name != "logs"
            or parent.parent.name != ".system_generated" or parent.parents[2].name != "brain"):
        return None
    items = [parse_json(line) for line in lines if line.strip()]
    model_rows = [item for item in items if isinstance(item, dict) and item.get("source") == "MODEL"
                  and item.get("type") == "PLANNER_RESPONSE" and item.get("status") == "DONE"]
    identities = {item.get("model") for item in model_rows}
    if len(identities) != 1:
        return None
    return {"run_id": parent.parents[1].name, "served_model": identities.pop(), "provider": "antigravity"}


def original_identity(path, raw):
    text = raw.decode("utf-8-sig")
    lines = text.splitlines()
    codex = codex_identity(text.splitlines(keepends=True))
    if codex:
        return codex
    antigravity = antigravity_identity(path, lines)
    if antigravity:
        return antigravity
    start = next((index for index, line in enumerate(lines) if line.lstrip().startswith("{")), None)
    if start is None:
        raise ValueError("Unrecognized original launcher artifact.")
    # Claude can prefix its result with launcher warnings. Parse the entire
    # remaining JSON document so model-authored result text is never scanned.
    document = parse_json("\n".join(lines[start:]))
    if not isinstance(document, dict):
        raise ValueError("Expected structured original launcher evidence.")
    observed = claude_identity(document) or host_identity(document)
    if not observed:
        raise ValueError("Unrecognized or ambiguous original launcher artifact.")
    return observed
