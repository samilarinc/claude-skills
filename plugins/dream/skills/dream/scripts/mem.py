#!/usr/bin/env python3
import argparse
import datetime as dt
import json
import math
import re
import shutil
import tarfile
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

CLAUDE = Path.home() / ".claude"
PROJECTS = CLAUDE / "projects"
BACKUPS = CLAUDE / "backups"
STATE = CLAUDE / "dream"
LAST_RUN = STATE / "last-run"
ANGRY_WORDS = STATE / "angry-words.txt"
HOME_PREFIX = re.sub(r"[^A-Za-z0-9]", "-", str(Path.home()))
SECRET = re.compile(
    r"glpat-|gh[pousr]_\w{20}|AKIA[0-9A-Z]{12}|BEGIN [A-Z ]*PRIVATE KEY|://[^/\s:@]+:[^/\s@]+@"
    r"|\b(password|passwd|parola|şifre|secret|token|api[_ ]?key)\b\s*(is|:|=)\s*[`\"']?(?=\S*\d)[^\s`\"']{6,}"
    r"|\badmin\s*/\s*\S*\d",
    re.I,
)

ANGRY = (
    r"yeter|saçma\w*|bıktım|allah aşkına|demedim mi|dedim ya|kaç kere|kaç defa|bir daha|yine mi|hala|hâlâ|niye|neden|kim dedi|unutma\w*|sakın|asla|yapma|yazma"
    r"|istemiyorum|gereksiz|again|already told|told you|how many times|stop|don't|do not|never|why did|why are|wrong|annoying|unnecessary|useless"
)
STALE_WORDS = re.compile(
    r"\b(tomorrow|next week|pending|not merged|unmerged|waiting for|waits for|in progress|uncommitted|not pushed|never pushed|MRs? open|TODO|remind|at chat start"
    r"|still open|not deployed|as of \d{4}-\d\d-\d\d|not verified)\b",
    re.I,
)
ENTITIES = {
    "ip": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "ssh host": re.compile(r"\bssh (?:-\S+ )*([a-z][\w.-]{3,})"),
    "url": re.compile(r"https?://([\w.-]+\.\w+(?:/[\w./-]*\w)?)"),
    "host": re.compile(r"\b(?:[a-z0-9-]+\.){2,}(?:tech|com|tr|io|dev|net|org)\b"),
    "jira": re.compile(r"\b[A-Z][A-Z0-9]{2,}-\d+\b"),
    "path": re.compile(r"(?:~|/home/\w+|/opt|/etc)/[\w./-]*\w"),
}
WORD = re.compile(r"[^\W\d_][\w-]{2,}")
FALLBACK_DAYS = 30


def memory_dirs(needle: str) -> list[Path]:
    return [d for d in sorted(PROJECTS.glob("*/memory")) if needle.lower() in d.parent.name.lower() and any(d.glob("*.md"))]


def notes(folder: Path) -> list[Path]:
    return sorted(f for f in folder.glob("*.md") if f.name != "MEMORY.md")


def project_label(folder: str) -> str:
    return folder.removeprefix(HOME_PREFIX).strip("-") or "~"


def label(f: Path) -> str:
    return f"{project_label(f.parent.parent.name)}/{f.stem}"


def body(f: Path) -> str:
    return re.sub(r"\A---\n.*?\n---\n", "", f.read_text(), flags=re.S)


def all_notes(needle: str) -> list[Path]:
    return [f for folder in memory_dirs(needle) for f in notes(folder)]


def last_run() -> dt.datetime:
    if LAST_RUN.exists():
        return dt.datetime.fromisoformat(LAST_RUN.read_text().strip())
    return dt.datetime.now() - dt.timedelta(days=FALLBACK_DAYS)


def backup(_: argparse.Namespace) -> None:
    target = BACKUPS / f"dream-{dt.datetime.now():%Y-%m-%d-%H%M%S}"
    target.mkdir(parents=True)
    target.chmod(0o700)
    with tarfile.open(target / "memory.tgz", "w:gz") as tar:
        for folder in memory_dirs(""):
            tar.add(folder, arcname=str(folder.relative_to(PROJECTS)))
    if (CLAUDE / "CLAUDE.md").exists():
        shutil.copy2(CLAUDE / "CLAUDE.md", target / "CLAUDE.md")
    print("backup:", target)


def overview(args: argparse.Namespace) -> None:
    files, rows = [], []
    for folder in memory_dirs(args.filter):
        own = notes(folder)
        files += own
        rows.append((sum(f.stat().st_size for f in folder.glob("*.md")), len(own), folder.parent.name))
    print(f"{len(files)} notes, {sum(r[0] for r in rows) / 1000:.0f} KB, {len(rows)} projects\n")
    for size, count, name in sorted(rows, reverse=True):
        print(f"{size:7} {count:4}  {name}")
    print("\nlargest notes")
    for f in sorted(files, key=lambda f: -f.stat().st_size)[:25]:
        print(f"{f.stat().st_size:7}  {f.parent.parent.name}/{f.stem}")


def message_text(entry: dict) -> str:
    """The text a person typed, or an empty string for tool results, notifications and other generated entries."""
    if entry.get("type") == "attachment":
        source = entry.get("attachment") or {}
        content = source.get("prompt")
    else:
        source = entry
        content = (entry.get("message") or {}).get("content")
    if entry.get("isMeta") or entry.get("isSidechain") or (source.get("origin") or {}).get("kind") != "human":
        return ""
    if isinstance(content, list):
        content = " ".join(part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") == "text")
    if not isinstance(content, str):
        return ""
    if command := re.search(r"<command-name>(.*?)</command-name>", content):
        arguments = re.search(r"<command-args>(.*?)</command-args>", content, re.S)
        return f"{command[1]} {arguments[1] if arguments else ''}"
    # Pasted text is not the user's own words
    content = re.sub(r"<pasted_content\b.*?</pasted_content\b[^>]*>", " [pasted text] ", content, flags=re.S)
    return re.sub(r"<(system-reminder|browser_instruction)\b.*?</\1>", " ", content, flags=re.S)


def typed_messages(needle: str, since: dt.datetime) -> list[tuple[dt.datetime, str, str]]:
    found = []
    history = CLAUDE / "history.jsonl"
    for line in history.read_text(errors="replace").splitlines() if history.exists() else []:
        try:
            entry = json.loads(line)
            when = dt.datetime.fromtimestamp(entry["timestamp"] / 1000)
        except (ValueError, KeyError, TypeError):
            continue
        # Memory folder names replace every non-alphanumeric character of the path with "-"
        found.append((when, re.sub(r"[^A-Za-z0-9]", "-", entry.get("project") or ""), entry.get("display") or ""))
    # history.jsonl only has what was typed in the terminal; the desktop app and the IDE extensions are only in the transcripts
    for transcript in PROJECTS.glob("*/*.jsonl"):
        project = transcript.parent.name
        if needle.lower() not in project.lower() or transcript.stat().st_mtime < since.timestamp():
            continue
        with transcript.open(errors="replace") as lines:
            for line in lines:
                if '"human"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    when = dt.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                found.append((when, project, message_text(entry)))
    messages, seen = [], {}
    for when, project, raw in sorted(found):
        text = " ".join(raw.split())
        key = (project, text[:200])
        if not text or when < since or needle.lower() not in project.lower():
            continue
        # The same message can be in both sources, and again in a resumed or forked session
        if key not in seen or when - seen[key] > dt.timedelta(minutes=30):
            messages.append((when, project, text))
        seen[key] = when
    return messages


def prompts(args: argparse.Namespace) -> None:
    since = dt.datetime.fromisoformat(args.since) if args.since else last_run()
    extra = [w for w in ANGRY_WORDS.read_text().split("\n") if w.strip()] if ANGRY_WORDS.exists() else []
    angry = re.compile(rf"\b({'|'.join([ANGRY, *extra])})\b", re.I)
    for when, project, text in typed_messages(args.filter, since):
        if not args.angry or angry.search(text):
            print(f"{when:%m-%d %H:%M} [{project_label(project)}] {text[:400]}")


def check(args: argparse.Namespace) -> None:
    problems = 0
    for folder in memory_dirs(args.filter):
        index_file = folder / "MEMORY.md"
        indexed = set(re.findall(r"\(([\w.-]+)\.md\)", index_file.read_text())) if index_file.exists() else set()
        own = {f.stem for f in notes(folder)}
        found = [f"not in index: {n}" for n in sorted(own - indexed)] + [f"index line without file: {n}" for n in sorted(indexed - own)]
        for f in notes(folder):
            text = f.read_text()
            found += [f"dead link in {f.stem}: {link}" for link in sorted(set(re.findall(r"\[\[([\w.-]+)\]\]", text)) - own)]
            head = re.match(r"---\n(.*?)\n---\n", text, re.S)
            if not head or not re.search(r"^name:", head[1], re.M) or not re.search(r"^description:", head[1], re.M):
                found.append(f"bad frontmatter: {f.stem}")
            if re.search(r"(Related|See also): *[.,]?$|\(\)\.$", text, re.M):
                found.append(f"empty leftover: {f.stem}")
        problems += len(found)
        for problem in found:
            print(f"{folder.parent.name}: {problem}")
    print(f"{problems} problems")


def secrets(args: argparse.Namespace) -> None:
    hits = 0
    for folder in memory_dirs(args.filter):
        for f in sorted(folder.glob("*.md")):
            for number, line in enumerate(f.read_text().splitlines(), 1):
                if SECRET.search(line):
                    hits += 1
                    print(f"{f}:{number}")
    print(f"{hits} lines to look at")


def similar(files: list[Path], wanted: set[Path], limit: int) -> None:
    texts = [Counter(w.lower() for w in WORD.findall(f"{f.stem.replace('-', ' ')} {body(f)}")) for f in files]
    seen = Counter(w for words in texts for w in words)
    vectors = []
    for words in texts:
        weights = {w: (1 + math.log(n)) * math.log(len(files) / seen[w]) for w, n in words.items() if 1 < seen[w] < len(files) / 4}
        norm = math.sqrt(sum(v * v for v in weights.values())) or 1
        vectors.append({w: v / norm for w, v in weights.items()})
    pairs = []
    for a, b in combinations(range(len(files)), 2):
        score = sum(v * vectors[b].get(w, 0) for w, v in vectors[a].items())
        if score >= 0.2 and wanted & {files[a], files[b]}:
            pairs.append((score, files[a], files[b]))
    print(f"## similar notes ({len(pairs)} pairs, top {limit}; * = different projects)")
    for score, a, b in sorted(pairs, key=lambda p: -p[0])[:limit]:
        print(f"{score:.2f} {'*' if a.parent != b.parent else ' '} {label(a)}  <->  {label(b)}")


def cross(args: argparse.Namespace) -> None:
    files = all_notes("")
    wanted = {f for f in files if args.filter.lower() in f.parent.parent.name.lower()}
    similar(files, wanted, args.limit)
    print("\n## the same thing named in more than one project")
    for kind, pattern in ENTITIES.items():
        where = defaultdict(set)
        for f in files:
            for value in pattern.findall(body(f)):
                where[value.rstrip(".")].add(f)
        for value, holders in sorted(where.items()):
            if len({f.parent for f in holders}) > 1 and len(holders) <= 6 and value not in ("127.0.0.1", "0.0.0.0") and holders & wanted:
                print(f"{kind:8} {value}: {', '.join(sorted(label(f) for f in holders))}")


def stale(args: argparse.Namespace) -> None:
    for f in all_notes(args.filter):
        text = body(f)
        # Only paths of this machine: /opt and /etc in notes usually belong to a server or a vehicle
        missing = sorted({p for p in re.findall(rf"(?:~|{re.escape(str(Path.home()))})/[\w./-]*\w", text) if not Path(p).expanduser().exists()})
        words = sorted({m.group(0).lower() for m in STALE_WORDS.finditer(text)})
        if missing or words:
            print(f"{label(f)}" + (f"\n    missing here: {', '.join(missing)}" if missing else "") + (f"\n    wording: {', '.join(words)}" if words else ""))


def mentions(args: argparse.Namespace) -> None:
    pattern = re.compile(args.filter, re.I)
    for f in sorted(PROJECTS.glob("*/memory/*.md")) + [f for f in [CLAUDE / "CLAUDE.md"] if f.exists()]:
        for number, line in enumerate(f.read_text().splitlines(), 1):
            if hit := pattern.search(line):
                print(f"{f}:{number}: {line[max(0, hit.start() - 80) : hit.end() + 120].strip()}")


def changed(args: argparse.Namespace) -> None:
    since = last_run()
    print(f"since {since:%Y-%m-%d %H:%M}\n## notes")
    for f in all_notes(args.filter):
        if f.stat().st_mtime > since.timestamp():
            print(label(f))
    print("## projects with chats")
    for folder in sorted(PROJECTS.glob("*")):
        count = sum(1 for f in folder.glob("*.jsonl") if f.stat().st_mtime > since.timestamp())
        if count and args.filter.lower() in folder.name.lower():
            print(f"{count:4}  {folder.name}")


def done(_: argparse.Namespace) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    LAST_RUN.write_text(dt.datetime.now().isoformat(timespec="seconds"))
    print("last run saved:", LAST_RUN.read_text())


parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest="command", required=True)
for function in (backup, changed, overview, prompts, cross, stale, mentions, check, secrets, done):
    command = commands.add_parser(function.__name__)
    command.set_defaults(run=function)
    if function is mentions:
        command.add_argument("filter", metavar="regex")
    elif function not in (backup, done):
        command.add_argument("filter", nargs="?", default="")
    if function is prompts:
        command.add_argument("--since")
        command.add_argument("--angry", action="store_true")
    if function is cross:
        command.add_argument("--limit", type=int, default=40)
arguments = parser.parse_args()
arguments.run(arguments)
