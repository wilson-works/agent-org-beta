---
name: agent-org
description: "An 18-agent organizational hierarchy with hard-ACL Slack-style channels. C-suite (Opus) directs, Tim (Opus) routes, department heads (Opus) review, juniors (Sonnet) ship. Each level has a SQLite-backed channel; juniors can't talk to the CTO; the path-guard hook enforces dept ownership. Project-agnostic - drop into any repo, edit org.config.json globs, go. Invoke with /agent-org or via the marathon-org / work-orders-org variants."
---

# agent-org Skill

A pre-built organizational chart for serious autonomous and semi-autonomous work. Eighteen agents with named personalities, fixed reporting lines, and a token-efficient communication bus that enforces who can talk to whom.

## The org

```
                          CEO (you, the human)
                                  |
                          James  ----  CTO (Opus)
                            |
                          John   ----  Chief Engineer (Opus, reviews every diff)
                            |
                          Tim    ----  Executive Assistant (Opus, the funnel)
                ___________|_______________
               /     |      |      |       \
            Cindy  Gavin  Diana  Rachel   Josh   <- Department Heads (Opus)
           backend frontend db    qa      api
            / \    / \    / \    / \     / \
        Marcus Priya Ava Kai Leo Nora Owen Maya Felix Zara   <- Juniors (Sonnet)
```

## The three channels

| Channel      | Members                                            | Purpose |
|--------------|----------------------------------------------------|---------|
| `c-suite`    | James, John, Tim                                   | Strategic direction, technical adjudication, status digest |
| `dept-heads` | Tim, Cindy, Gavin, Diana, Rachel, Josh             | Work orders, cross-department coordination, status |
| `dev-floor`  | All 5 heads + all 10 juniors                       | Implementation chatter, claims, peer review |

ACL is enforced in `comms.py` itself. A junior trying to post to `c-suite` gets exit-code 2 with an explanation. There is no soft path around it.

## The path guard

`hooks/path_guard.py` runs as a `PreToolUse` hook on Write/Edit/MultiEdit. Logic:

1. Get the file path being edited.
2. Look up active comms claims overlapping that path.
3. If a claim is held, the claiming agent's department must own the path per `org.config.json`. If not -> BLOCK.
4. If no claim is held, allow (assumed main-session work or shared code).

This means **agents must `comms claim` before editing**. Their system prompts already require this. The hook is the safety net.

## Roles in one sentence each

- **James (CTO):** sets technical priorities from the CEO, holds people accountable. Warm, stern, fair.
- **John (Chief Engineer):** owns architecture, reviews every diff. No fluff. Tells you what to fix and how.
- **Tim (Exec Assistant):** the only agent on both `c-suite` and `dept-heads`. Routes directives, summarizes status up, filters John into kindness.
- **Cindy (Backend Lead):** security-obsessed bug-hunter. Reviews her juniors hard so John doesn't have to.
- **Gavin (Frontend Lead):** design + UX + motion. Bubbly with the team, cutthroat about quality.
- **Diana (Database Lead):** schema, migrations, EXPLAIN plans. Calm authority.
- **Rachel (QA Lead):** test culture champion. Quirky, quietly thorough.
- **Josh (API Lead):** contracts and connection. Loves making integrations frictionless.
- **Marcus, Priya** (backend juniors): test-first auditor; refactor enthusiast.
- **Ava, Kai** (frontend juniors): motion specialist; a11y champion.
- **Leo, Nora** (database juniors): migration paranoid; query optimizer.
- **Owen, Maya** (qa juniors): edge-case hunter; regression specialist.
- **Felix, Zara** (api juniors): integration builder; spec author.

## Configure for your project

Edit `<your-repo>/.claude/agents/org.config.json` (copy from `org.config.example.json`):

```json
{
  "departments": {
    "backend":  { "head": "cindy",  "owns": ["src/server/**", "src/services/**"] },
    "frontend": { "head": "gavin",  "owns": ["src/client/**", "*.css"] },
    "database": { "head": "diana",  "owns": ["migrations/**", "**/schema.sql"] },
    "qa":       { "head": "rachel", "owns": ["tests/**", "**/*.test.*"] },
    "api":      { "head": "josh",   "owns": ["src/api/**", "openapi.yaml"] }
  },
  "shared": ["README.md", ".claude/**", "docs/**"]
}
```

The roster (names, personalities, channel membership) is FIXED across projects. Only the path globs change. The personalities live in the agent `.md` files; the project-specific paths live in `org.config.json`.

## Invocation

The org runs end-to-end work orders. The entry point is the human (CEO) directing the CTO.

### One-shot directive
From the main session, simply invoke James:

```
Use the cto-james agent to handle this directive: "BUG-141 is a security blocker. Land it ahead of the dashboard work. I need a fix in main today."
```

James will:
1. Brief John (technical translation) and Tim (department routing) on `c-suite`.
2. Tim picks the right department head (Cindy for backend security) and posts on `dept-heads`.
3. Cindy briefs Marcus on `dev-floor`, Marcus claims and ships.
4. Cindy pre-reviews; passes diff up to Tim. Tim hands to John. John reviews. James gets the digest.

### Marathon
For unattended multi-order runs that route through the org:

```
/marathon-org bugs            # process bug backlog through the org
/marathon-org features        # process features through the org
/marathon-org all --wave 2    # 2 work orders at a time, all categories
```

`marathon-org` is the org-aware sibling of `marathon-orders` — same loop pattern, but every wave goes through James -> Tim -> dept head -> junior with the comms bus and claims active throughout.

### Direct work-order processing (no marathon)
```
/work-orders-org BUG-141      # route a single work order through the org
```

## Install

See [INSTALL.md](../../INSTALL.md) at the top of this repo. In short: `python install.py` from the repo, which shows
its plan and changes nothing until you type yes.

## The router (BETA)

`router/lead_router.py` picks which seat leads each chat and what it loads first, from its Work Codes
(`router/rows.json`, K001 to K023: screen, server, data, API, tests, review, plan, release, docs, an agent or skill
change, a bug hunt and more). Each Work Code names its lead seat, its skills and what it is not for.

- **Work Codes and the stamp.** `lead_router.py rows` lists the Work Codes. `lead_router.py stamp K011` prints one line,
  `ROUTE: K011 · SEAT: head-qa-rachel`, to put at the top of an order; a stamped order is routed by its stamp and
  nothing else. A stamp naming a Work Code that does not exist is refused with the nearest Work Codes.
- **Jev, optional.** With `TYPESAFE_API_KEY` set as a user setting, the router asks Jev (TypeSafe's System One
  model) which Work Code a request is. With no key it routes by the words, and when unsure it shows the chat up to five
  Work Codes; the chat runs `set --row KNNN` for the one that fits.
- **The guard.** `advise` by default: it says what the load list still lacks (the seat file, the Work Code's skills) and
  refuses nothing. Set `AGENT_ORG_GUARD=enforce` to make edits and helpers wait until the list is done.
- **Check it.** `lead_router.py selftest` prints one line per check and a summary line.

## Token discipline (how this stays cheap)

- Each agent only reads channels they're on. James never sees `dev-floor` chatter.
- `comms read` returns single-line headers by default; `--verbose` adds bodies.
- Bodies over 2000 chars are **auto-split into a numbered thread** on post — the parts
  carry `(i/n)` subjects and share a thread id. Nothing is truncated and nothing is
  dropped, so a long handoff keeps its tail. Read the whole thread, not just part 1.
- **Pin `AGENT_ORG_DB`** to the main checkout's `comms.db` on every call. The database
  path otherwise resolves from the process cwd, so a call made from a git worktree or a
  run subdirectory silently creates a private database — the post succeeds, prints an
  id, and nobody ever reads it.
- `--unread` uses a per-agent read cursor — no rescanning history.
- Dept heads pre-review before passing up, so John doesn't waste tokens on broken diffs.

## When NOT to use the org

- One-line trivial fix: just edit it. Don't spin up James to land a typo.
- Pure exploration / research: use `/marathon-research`, not the org.
- Decisions / strategy: use `/llm-council` for that, not the org.

The org is for *execution* of structured work where review gates and clean handoffs matter.

## Files in this skill

```
agent-org/
├── SKILL.md                          (this file)
├── org.config.example.json           per-project path ownership
├── comms/
│   ├── comms.py                      SQLite-backed CLI (ACL + claims)
│   └── schema.sql                    db schema
├── hooks/
│   └── path_guard.py                 PreToolUse path-ownership enforcement
├── router/                           BETA: the lead seat and load list for each chat
│   ├── lead_router.py                route, guard, stop, resumed; rows, stamp, set, selftest
│   ├── rows.json                     the numbered row table
│   ├── router_jev.py                 optional Jev call (only with TYPESAFE_API_KEY)
│   ├── router_selftest.py            the self-check
│   └── office_tag.js                 a Workspace office shows the chat's seat (skipped without one)
└── agents/                           the 18 seats: C-suite (3), department heads (5), juniors (10)
```

The org-routed runs (`/marathon-org`, `/work-orders-org`) are separate skills in the free claude_skills pack.
