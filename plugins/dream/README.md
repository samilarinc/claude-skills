# dream

Claude Code keeps memory notes per project. Over time they go stale, repeat each other and contradict each other, and a rule you taught it in one project is unknown in the next. `dream` goes through them and cleans up.

- **Checks every note with evidence**: a commit, a file or your own words. What can't be checked is marked, not guessed.
- **Compares projects**: finds the same server, path, ticket or rule in several projects and fixes contradictions.
- **Learns from repeated complaints**: if you had to say the same thing twice, it becomes a rule. If the rule existed and was ignored, it finds out why.
- **Finds what never reached a note**: reads how your sessions ended, not only what you typed.
- **Checks quiet notes too**: it records when each note was last checked, and every run takes the next 20 in line.
- **Shows what changed**, and brings back a single note if you don't like the result.
- **Doesn't overwrite other sessions**: if a note changed after `dream` read it, the write is refused.
- **Remembers your decisions**, so it doesn't ask the same thing again.

## Install

```bash
claude plugin marketplace add samilarinc/claude-skills
claude plugin install dream@samilarinc
```

## Usage

It runs only when you type it.

| Command | Does |
|---|---|
| `/dream:dream dryrun` | Reviews and lists the proposed changes, changes nothing (`plan` is the same) |
| `/dream:dream` | Reviews what changed since the last run, plus 20 notes that waited longest |
| `/dream:dream full` | Reviews every note |
| `/dream:dream docs` | Also reviews `CLAUDE.md` and `AGENTS.md` files |
| `/dream:dream my-project` | Only projects whose folder name matches |

Start with `/dream:dream dryrun full`. This is an early version: read the proposed changes before you let it write.

## What it reads and writes

- Reads the memory notes and chat history in `~/.claude`, and your local git repos (including `git fetch`) to verify notes.
- Writes the memory notes, `~/.claude/dream/` (your decisions, the time of the last run and when each note was checked) and a backup in `~/.claude/backups/dream-<time>/` before each run that changes something.
- Asks before it changes `~/.claude/CLAUDE.md`. Never commits, pushes or posts anything.
- The bundled script makes no network requests. Claude reads the notes and messages as part of your normal session.

A backup is a full copy of the old notes. If a note held a password, the backup still holds it.

To undo one note, ask for it: "restore the note X". To undo a run, unpack `memory.tgz` from the backup into `~/.claude/projects/`. Notes created after the backup stay.

## Your own complaint words

Built-in complaint words are English and Turkish. Add your own, one regular expression per line, in `~/.claude/dream/angry-words.txt`.

## Requirements

Python 3.10 or newer. No packages.

## License

MIT
