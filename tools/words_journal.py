"""Build the journal from the workers' labels. No model: the owner's text is copied exactly from <root>.

Reads <root>/sort/labels/*.tsv, ids.jsonl and projects.txt (the project names, one per line).
Writes <root>/journal/by-project/<project>.md (rulings, ideas, facts, corrections in the owner's exact words)
and <root>/journal/by-day/<month>.md (every message, one line each), plus CHECK.md with what is missing.
Step 4 of 4. Exits with an error when any message has no label, so a gap cannot pass quietly.
Usage: python -I tools/words_journal.py [--root <folder>]
"""
import collections
import glob
import json
import os
import re
import sys



def words_root():
    """Where the pulled words live: --root <folder>, or CANON_WORDS_ROOT, or record/owner-words in this repository."""
    if "--root" in sys.argv:
        return os.path.abspath(sys.argv[sys.argv.index("--root") + 1])
    return os.environ.get("CANON_WORDS_ROOT") or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "record", "owner-words")

ROOT = words_root()
SORT = os.path.join(ROOT, "sort")
OUT = os.path.join(ROOT, "journal")
PROJECTS = {"personal", "unclear"}
projects_file = os.path.join(SORT, "projects.txt")
if os.path.exists(projects_file):
    with open(projects_file, encoding="utf-8") as fh:
        PROJECTS |= {ln.strip().lower() for ln in fh if ln.strip() and not ln.startswith("#")}
KINDS = {"ruling", "order", "correction", "idea", "question", "fact", "answer", "paste"}
VERBATIM = ("ruling", "idea", "fact", "correction")
LONG = 4000

ALIAS = {}  # old project name -> current name, when a project was renamed
HELD = "personal, kept in the transcript only"
held = set()
hold_file = os.path.join(SORT, "pointer-only.txt")
if os.path.exists(hold_file):
    with open(hold_file, encoding="utf-8") as fh:
        held = {ln.strip() for ln in fh if ln.strip() and not ln.startswith("#")}
not_owner = set()
nh_file = os.path.join(SORT, "not-owner.txt")
if os.path.exists(nh_file):
    with open(nh_file, encoding="utf-8") as fh:
        not_owner = {ln.split("\t")[0].strip() for ln in fh if ln.strip() and not ln.startswith("#")}
WRAPS = [re.compile(r"<in-app-browser-context.*?</in-app-browser-context>", re.S),
         re.compile(r"<environment_context>.*?</environment_context>", re.S)]
INNER = re.compile(r"<realtime_delegation>\s*<input>(.*?)</input>", re.S)


def clean(text):
    """Drop app boilerplate the tools wrap around what the owner said. The owner's own words are not changed."""
    m = INNER.search(text)
    if m:
        text = m.group(1)
    for w in WRAPS:
        text = w.sub("", text)
    if "## My request:" in text and text.lstrip().startswith("# Files mentioned by the user"):
        head, _, tail = text.partition("## My request:")
        files = re.findall(r"^## (.+?):", head, re.M)
        text = tail.strip() + ("\n[files attached: " + ", ".join(files) + "]" if files else "")
    return text.strip()


ids = {}
with open(os.path.join(SORT, "ids.jsonl"), encoding="utf-8") as fh:
    for line in fh:
        r = json.loads(line)
        ids[r["id"]] = r
labels, bad_lines, dupes = {}, [], 0
for path in sorted(glob.glob(os.path.join(SORT, "labels", "*.tsv"))):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for n, line in enumerate(fh, 1):
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) < 4 or parts[0] not in ids:
                if line.strip():
                    bad_lines.append(f"{os.path.basename(path)} line {n}")
                continue
            mid, project, kind = parts[0], parts[1].strip().lower(), parts[2].strip().lower()
            project = ALIAS.get(project, project)
            if project not in PROJECTS:
                project = "unclear"
            if mid in held:
                labels[mid] = ("personal", "fact", HELD)
                continue
            if mid in not_owner:
                labels[mid] = (project, "paste", "[not the owner's words: sent by a script or a headless run] " + " ".join(parts[3:]).strip())
                continue
            if kind not in KINDS:
                kind = "order"
            if mid in labels:
                dupes += 1
            labels[mid] = (project, kind, " ".join(parts[3:]).strip())

texts = {}
for path in glob.glob(os.path.join(ROOT, "*.jsonl")):
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as fh:
        texts[name] = [json.loads(line)["text"] for line in fh]


def text_of(mid):
    r = ids[mid]
    return texts[r["file"]][r["line"]]


os.makedirs(os.path.join(OUT, "by-project"), exist_ok=True)
os.makedirs(os.path.join(OUT, "by-day"), exist_ok=True)
by_project = collections.defaultdict(list)
by_month = collections.defaultdict(list)
for mid in sorted(labels):
    by_project[labels[mid][0]].append(mid)
    by_month[ids[mid]["when"][:7]].append(mid)

tally = collections.Counter()
for project, mids in by_project.items():
    with open(os.path.join(OUT, "by-project", project + ".md"), "w", encoding="utf-8") as fh:
        fh.write(f"# {project}: the owner's rulings, ideas, facts and corrections, in the owner's words\n\n")
        fh.write("Oldest first. Orders, questions, short answers and pastes are in by-day only.\n")
        day = ""
        for mid in mids:
            p, kind, gist = labels[mid]
            tally[(p, kind)] += 1
            if kind not in VERBATIM:
                continue
            r = ids[mid]
            if r["when"][:10] != day:
                day = r["when"][:10]
                fh.write(f"\n## {day}\n")
            if mid in held:
                fh.write(f"\n**{r['when'][11:16]}** ({r['tool']}, {mid}): {HELD}\n")
                continue
            body = clean(text_of(mid))
            if len(body) > LONG:
                body = body[:LONG] + f"\n[cut; {len(body)} characters in all, full text in {r['file']} line {r['line'] + 1}]"
            quoted = "\n".join("> " + ln for ln in body.splitlines())
            fh.write(f"\n**{r['when'][11:16]} {kind}** ({r['tool']}, {mid}): {gist}\n\n{quoted}\n")
for month, mids in by_month.items():
    with open(os.path.join(OUT, "by-day", month + ".md"), "w", encoding="utf-8") as fh:
        fh.write(f"# {month}: every message, one line each\n\nThe short line after each entry is a model's gist of the message, not a quotation.\n")
        day = ""
        for mid in mids:
            p, kind, gist = labels[mid]
            r = ids[mid]
            if r["when"][:10] != day:
                day = r["when"][:10]
                fh.write(f"\n## {day}\n\n")
            fh.write(f"- {r['when'][11:16]} {r['tool']} [{p}, {kind}] {gist} ({mid})\n")

missing = sorted(set(ids) - set(labels))
missing_chunks = collections.Counter(ids[m]["chunk"] for m in missing)
lines = ["# Journal check", "", f"- messages: {len(ids)}", f"- labeled: {len(labels)}", f"- not labeled: {len(missing)}",
         f"- label lines that could not be read: {len(bad_lines)}", f"- labeled twice: {dupes}", ""]
if bad_lines:
    lines.append("Label lines that could not be read: " + ", ".join(bad_lines))
if missing_chunks:
    lines.append("Pieces with unlabeled messages: " + ", ".join(f"{c} ({n})" for c, n in sorted(missing_chunks.items())))
lines += ["", "| project | " + " | ".join(sorted(KINDS)) + " |", "|---|" + "---|" * len(KINDS)]
for p in sorted(PROJECTS):
    lines.append(f"| {p} | " + " | ".join(str(tally[(p, k)]) for k in sorted(KINDS)) + " |")
with open(os.path.join(OUT, "CHECK.md"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
if missing or bad_lines:
    # The pages were written, but they are incomplete. Say so in the exit code, not only in CHECK.md.
    sys.exit(f"Journal incomplete: {len(missing)} message(s) not labeled, {len(bad_lines)} label line(s) unreadable"
             + (f" (first: {bad_lines[0]})" if bad_lines else "") + ". See CHECK.md.")
