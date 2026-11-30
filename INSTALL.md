# Installing the Agent Org beta

## With the installer

```
python install.py --project <your project folder> [--dry-run] [--yes]
```

- With no flag it prints the plan and asks. Only `yes` makes changes; anything else changes nothing.
- `--dry-run` prints the plan and stops.
- `--yes` skips the question (read the plan with `--dry-run` first).

Each line of the plan starts with a mark: `+` will be added, `=` already there, `!` a file of yours with the same
name, which is kept as it is (delete it first if you want ours).

## What goes where

| From this repo | Into your project | What it is |
|---|---|---|
| `skills/agent-org/agents/*.md` | `.claude/agents/` | the 18 seats |
| `skills/agent-org/org.config.example.json` | `.claude/agents/org.config.json` | which folders each department owns: edit the globs |
| `skills/agent-org/comms/` | `.claude/comms/` | the message board (`comms.py`, its database is made on first use) |
| `skills/agent-org/hooks/path_guard.py` | `.claude/hooks/` | keeps a department inside its folders |
| `skills/agent-org/router/` | `.claude/router/` | the router, its Work Codes (`rows.json`), the optional Jev call, the office tag, the self-check |
| `skills/agent-org/SKILL.md` | `.claude/skills/agent-org/` | so `/agent-org` works in the project |

The router keeps its working notes in `.claude/router/state/` (one small file per chat, and a log of names and
counts, never what you typed). That folder ignores itself in git.

## The hook entries

Added to `.claude/settings.json`, after any you already have. An entry that already runs the same script in the same
mode is not added twice. Each time the installer changes the file, it first copies it to
`settings.json.before-agent-org`.

| Event | Matcher | Runs |
|---|---|---|
| `UserPromptSubmit` | | `lead_router.py route` |
| `PreToolUse` | `Write\|Edit\|MultiEdit\|NotebookEdit\|Agent\|Task` | `lead_router.py guard` |
| `PreToolUse` | `Write\|Edit\|MultiEdit` | `path_guard.py` |
| `Stop` | | `lead_router.py stop` |
| `SessionStart` | `compact\|resume` | `lead_router.py resumed` |

Each runs the Python that ran the installer, with `-I`, on the full path of the file in your project. If you move the
project, run the installer again from the new place and delete the old entries.

## By hand

Copy the files as in the table, then add the entries above to `.claude/settings.json`, for example:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "command": "python -I \"<project>/.claude/router/lead_router.py\" route", "timeout": 10 }] }
    ]
  }
}
```

## Switches

- Jev: `TYPESAFE_API_KEY` in your user settings' `env` (on), or not there (off). See the README.
- The guard: `AGENT_ORG_GUARD` set to `enforce` in the project's settings `env`; anything else, or nothing, is advise.

## Check it

```
python .claude/router/lead_router.py selftest
python .claude/router/lead_router.py rows
python .claude/router/lead_router.py stamp K001
```

## Take it out

1. Delete the five entries above from `.claude/settings.json` (or put back `settings.json.before-agent-org`).
2. Delete `.claude/router/`, and if you no longer want the org, the 18 agent files, `.claude/comms/`,
   `.claude/hooks/path_guard.py` and `.claude/skills/agent-org/`.
