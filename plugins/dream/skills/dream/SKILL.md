---
name: dream
description: Consolidate Claude's memories against chat history and the real state of the repos - verify every note with evidence, cross-check projects for contradictions and duplicates, delete finished work, save recurring rules that were never written down, and refresh the workspace CLAUDE.md files. Use when the user types /dream or asks to clean up, review, compare or consolidate memories and notes.
argument-hint: "[plan | dryrun] [full] [docs] [project name]"
disable-model-invocation: true
---

# Dream

Arguments: `$ARGUMENTS`, any combination:

| Argument | Meaning |
|---|---|
| (none) | everything that changed since the last run, every note those changes touch, and the 20 notes that waited longest for a check |
| `full` | every note |
| `plan` or `dryrun` | same review, but change nothing: end with the list of proposed changes and ask. No backup, no `done` |
| `docs` | also the `CLAUDE.md` / `AGENTS.md` files (step 6) |
| a name | only projects that match it; cross-checks still look at all projects |

Memory lives per start folder in `~/.claude/projects/<folder>/memory/`: one fact per file plus the `MEMORY.md` index. Only the index is loaded at session start, and only for sessions started in that folder. Only `~/.claude/CLAUDE.md` is global. So a rule in one project's memory does not exist in the others, and the memory of `~` is not global.

Helper: `python3 ${CLAUDE_SKILL_DIR}/scripts/mem.py <command> [filter]`

| Command | Does |
|---|---|
| `backup` | tars all memories and `~/.claude/CLAUDE.md` into `~/.claude/backups/dream-<time>/` |
| `changed [filter]` | notes and projects with chats since the last run |
| `overview [filter]` | files and size per project, largest notes |
| `prompts [filter] [--since YYYY-MM-DD] [--angry]` | the user's own messages, by default since the last run; `--angry` = only complaints and "don't do this" messages; own words, one regex per line, go in `~/.claude/dream/angry-words.txt` |
| `cross [filter]` | similar notes, and IPs, hosts, URLs, paths and Jira keys that appear in more than one project |
| `stale [filter]` | notes with paths missing on this machine or with "pending / tomorrow / uncommitted" wording |
| `mentions <regex>` | every line in all memories and the global `CLAUDE.md` that mentions something |
| `check [filter]` | notes missing from the index, dead index lines, dead `[[links]]`, bad frontmatter |
| `secrets [filter]` | places that look like credentials, without printing values |
| `chats [filter] [--grep REGEX] [--since YYYY-MM-DD]` | without `--grep`: the last answers of every session since the last run; with it: every message, the user's and Claude's, that matches |
| `due [filter] [--days 30] [--limit 40]` | notes never checked, changed since their check, or checked too long ago; oldest first |
| `reviewed <project/note>... [--verdict true\|corrected\|"not verified"]` | records that these notes were checked today |
| `read <project/note>...` | prints notes and remembers the version you saw |
| `put <project/note>` | writes the note from stdin; refuses if it changed since `read`. `MEMORY.md` works too: `Documents-MyApp/MEMORY` |
| `drop <project/note>...` | deletes notes, same protection |
| `diff [filter] [--full] [--backup FOLDER]` | what changed since the newest backup |
| `restore <project/note> [--backup FOLDER]` | brings one note back from a backup (`read` it first if it still exists) |
| `done` | stores the time of this run |

The scripts only point at candidates. A hit is a place to read, not a finding.

## 1. Prepare

1. Read `~/.claude/dream/decisions.md`, if it exists: what the user already decided. Don't propose it again.
2. Run `backup` (not in plan mode).
3. Run `changed`, `overview`, `check`, `stale`, `cross`, `due`, `prompts` and `chats`, in parallel. `chats` shows what the sessions ended with: releases, merges, vehicle state and open points that never reached a note.

## 2. Judge each note, with evidence

Scope without `full` is the changed notes, the notes they touch, and the first 20 of `due`, so that notes nobody edits get checked too.

Read every note in scope with `read` and give it one verdict:

| Verdict | Evidence needed | Action |
|---|---|---|
| true | code, git, config or the user's words agree | keep, shorten if long |
| stale | the source says something else now | correct it |
| finished | merged, shipped, or the user closed it | delete, keep only a lasting lesson |
| not verified | the source can't be reached | keep and mark "not verified (date)" |

- Evidence is a commit, a file on the remote's default branch after `git fetch` (not the local checkout), or a quote with its date. Without evidence it is "not verified", never a guess.
- The user's own later words beat any note. "Close it", "all tested" or "don't remind me" (in any language) closes a topic for good.
- For a specific question search the transcripts with `chats --grep`, don't read them whole. What Claude said in a chat is a lead, not evidence: confirm it in git or in the user's words.
- Record every checked note with `reviewed`, with `--verdict "not verified"` where that is the case. Do it after writing, since a later edit makes the note due again. Never mark a note you did not read.
- More than about 100 notes: split the reading over at most 4 read-only subagents (`model: "sonnet"`), one per group of projects, and ask them for verdicts with evidence. Check the important ones yourself before writing. Their reports are not user approval.

## 3. Cross-check projects

- **Contradictions:** for each pair and shared name from `cross`, read the notes side by side. Same server, vehicle, tool or person, different claim: find out which is right (newer user words, then the source) and fix the wrong one. If only the user can know, ask at the end.
- **Duplicates:** two copies are fine only when sessions in both folders need the fact, and then they must say the same. Keep the detail in one place and a short version in the other. A rule that is in three or more projects is a candidate for the global file (step 5).
- **Wrong place:** a fact that is needed in sessions of another folder must be there too, else nobody loads it.
- **Ripple:** when a fact changed (dropped platform, renamed repo, new IP, new rule), run `mentions` for the old value and fix every note that still has it.
- **Repeated annoyance:** read `prompts --angry`. The same complaint twice and no note: write the rule. A note exists and it happened again: the note failed. Find out why (not loaded in that folder, vague index line, buried in a long note) and fix that, don't write a second note.
- **Loose ends:** unpushed commits, uncommitted work and abandoned branches that notes or chats mention: check them with git, read-only, and list what is really still open.

## 4. Write

- **Delete** finished work, deploy history, "remind at chat start" lines, copies of a rule that is already in the global `CLAUDE.md`, and what the code or git already says.
- **Merge** notes on the same topic. Turn an incident story into its lesson: what to check next time.
- **Add** rules the user repeated in chat that no note holds, with a short quote and date as the why. Once is an instruction for that task; twice is a rule.
- Keep decisions with their reason, non-obvious facts (addresses, quirks, order of steps) and still open points.
- Remove credentials. Point to where they are stored instead.
- Absolute dates. Index lines: one per note, up to about 150 characters, no status text.
- Write and delete only with `put` and `drop`, also for `MEMORY.md`: other sessions edit memories too. Read several notes in one `read` call, not in parallel calls. Subagents read with `cat`, and you `read` a note yourself before writing it. On `REFUSED`, run `read` again and redo the edit on the new text. Leave a note alone when a running session is working on its topic.
- A script that edits many notes must not leave empty "Related:" or "()" behind.

Before deleting a note that holds a safety rule, vehicle or server facts, or a decision with its reason, ask yourself what a future session would get wrong without it. If there is an answer, keep that part.

Then run `check` and `secrets` again until both are clean, and read `diff --full` once: every deleted line must be there on purpose.

## 5. Global rules

`~/.claude/CLAUDE.md` belongs to the user. Never edit it without an explicit yes. List rules that show up in several projects, point out contradictions between them (and with plugins or hooks), and ask. Add only the ones the user accepts, in their wording. After that delete the project copies the new global rule replaces.

Write every yes and no into `~/.claude/dream/decisions.md` with the date, one line each, so it is not asked again. Only the user's own decisions go there.

## 6. CLAUDE.md and AGENTS.md (only with `docs`)

- Files outside git (for example the `CLAUDE.md` of a workspace folder that holds several repos): back up into the same backup folder, verify against the default branches of the repos, rewrite short.
- Files in a repo: report what is wrong or too long. Change them only when the user says so, in a separate worktree, uncommitted. Team files have other authors: keep the team's own rules, don't replace them with the user's personal ones.
- Shortening: delete what an agent sees by opening the code (field lists, defaults, module lists, history). Keep safety behaviour, contracts between repos, units, commands and pitfalls. Read the result completely before calling it done.

## Never

- Commit, push, open or merge MRs, move Jira items, post messages, or connect to vehicles, servers or devices as part of a dream run.
- Delete anything outside the memory folders. If a leftover folder turns up, say what is in it and ask; use the system trash, not `rm`.

## Finish

Run `done`, unless this was a plan or a run limited to one project.

## Report

In the user's language, short: counts and size before and after, the new, changed and deleted notes from `diff` (and that `restore` brings one back), how many notes are still due, the notable corrections, what could not be verified, things that need the user's attention (uncommitted or unpushed work, open questions), and where the backup is (it still holds any credential that was removed). A question for the user goes last, in its own paragraph.
