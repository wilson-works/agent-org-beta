# Scrub before publishing (BETA)

Each grep below was run over the whole repo, this file included, with
`grep -rnI --exclude-dir=.git --exclude-dir=.scrub <flags> .` on 2026-11-29, after the last file change in this
commit. A result of 0 means no line matched.

The searches for private names read their patterns from `.scrub/*.txt` (`grep -f`). That folder is ignored by git
and never published, so this file does not itself carry the names it looks for. Reviewers on the maker's machine can
read it in the working copy.

| # | What it looks for | Flags | Result |
|---|---|---|---|
| 1 | Machine paths | `-i -E -f .scrub/1-machine-paths.txt` | 0 |
| 2 | A computer name | `-i -E -f .scrub/2-computer-name.txt` | 0 |
| 3 | User folder names | `-i -E -f .scrub/3-user-folders.txt` | 0 |
| 4 | The private office and its settings | `-i -E -f .scrub/4-private-office.txt` | 0 |
| 5 | Company and product names other than the maker's | `-i -E -f .scrub/5-companies.txt` | 0 |
| 6 | People's names (family, private agents, the private org's seats) | `-E -f .scrub/6-people.txt` | 0 |
| 7 | Private run words (rulings, time zone, machine roles) | `-E -f .scrub/7-run-words.txt` | 0 |
| 8 | Parts cut from the private router | `-i -E -f .scrub/8-cut-hq-parts.txt` | 0 |
| 9 | Client codes | `-E '\bC(0[0-9]\|10)\b'` | 0 |
| 10 | Office job IDs (a `d`, then 11 to 40 letters and digits with at least one digit) | `-P '\bd(?=[0-9a-z]*[0-9])[0-9a-z]{11,40}\b'` (UTF-8 locale) | 0 |
| 11 | Secrets (key prefixes of the common providers, private key blocks) | `-E -f .scrub/11-secrets.txt` | 0 |
| 12 | A key value next to the key's name | `-P 'TYPESAFE_API_KEY\W{1,6}[A-Za-z0-9_-]{12,}'` (UTF-8 locale) | 1: skills/agent-org/router/router_selftest.py:57, the list of environment variable names the self-check saves and restores; no value (a known match, kept) |

Allowed and present: `WilsonWorks` / `wilson-works` as the maker (LICENSE, README, and the Workspace office notes in
`lead_router.py`, `office_tag.js`, `rows.json`), and the Workspace's public folder layout (`50-AI/workspace`).

How the private content was kept out, besides the greps:

- The 18 agent files, `comms/`, `hooks/path_guard.py`, `org.config.example.json` and the body of `SKILL.md` are copied
  unchanged from the public claude_skills pack (`skills/agent-org`), which is already published.
- The router and its row table were written new for this repo. No table, example, log, test case or note was carried
  from the private router. The row skills were checked against the public pack's skill folders: all 25 ship there.
- The self-check makes its test key at run time, so no file holds it, and checks that the installer writes no key.
- `LICENSE` is the claude_skills MIT text with the maker, WilsonWorks Studios LLC, as the copyright holder (the
  claude_skills file names a person; the Workspace's names the company).
