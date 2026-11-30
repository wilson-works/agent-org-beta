# Agent Org (BETA)

**A software team of 18 Claude Code agents, and a router that tells each chat which of them leads it.**

This is a beta. It works, and it has a self-check, but it is new: expect rough edges, and please tell us what you
find (see [Feedback](#feedback)).

## What it is

- **The org.** Eighteen agents with names, jobs and fixed reporting lines: James (CTO), John (Chief Engineer), Tim
  (the assistant who routes work), five department heads (Gavin frontend, Cindy backend, Diana database, Rachel QA,
  Josh API) and two juniors under each head. They talk on a small local message board with rules about who may talk
  to whom, and a path guard keeps each department inside its own folders. This part is the free `agent-org` skill
  from [claude_skills](https://github.com/wilson-works/claude_skills).
- **The router (new in this beta).** Each kind of work has a **Work Code**, K001 to K023 (K001 screen, K004 server,
  K006 data, K011 tests, K014 code review, K016 release, and so on). When you start a chat, the router reads your
  request and picks its Work Code. The Work Code names the seat that leads the chat and the skills to load. The chat is told, in a few lines,
  who it is working as and what to read first.

## Install

You need [Claude Code](https://claude.com/claude-code) 2.1.293 or newer (the version the guard's advice was
checked on), Python 3.9 or newer and Git. Node.js is needed only for the
Workspace office tag.

### On its own, in any project

```
git clone https://github.com/wilson-works/agent-org-beta.git
cd agent-org-beta
python install.py --project <your project folder>
```

(On Windows use `py -3` in place of `python`.) The installer prints its plan: every file it will add, every hook it
will add to your project's `.claude/settings.json`, and what it keeps. Nothing changes until you type `yes`. It never
removes or rewrites a file or a hook entry of yours. Then open a new chat in the project, so the hooks load.

The skills each Work Code names come from the free claude_skills pack,
[github.com/wilson-works/claude_skills](https://github.com/wilson-works/claude_skills). Without it, the chat sees those
skills listed as "not installed" (they are then not required).

### Into a WilsonWorks Workspace

From your Hub folder:

```
git clone https://github.com/wilson-works/agent-org-beta.git 50-AI/agent-org-beta
python 50-AI/agent-org-beta/install.py --project .
```

The installer finds the Workspace office and says so in its plan. Then the office shows each chat under the seat
that leads it. Without a Workspace this step is skipped, silently.

[INSTALL.md](INSTALL.md) has the details, what each file is, and how to take it out again.

## How the router decides

In this order:

1. **A stamp.** An order whose first line is `ROUTE: K011 · SEAT: head-qa-rachel` is routed by that line and nothing
   else: an order carries its Work Code so the right seat leads it. Make the line with `lead_router.py stamp K011`.
   A stamp with a Work Code that does not exist is refused, with the nearest Work Codes named; it is never guessed.
2. **A seat you name.** "Gavin leads: ..." puts Gavin in the lead.
3. **A skill you type**, such as `/review-ui`.
4. **Jev**, if you turned it on (below).
5. **The words** of your request.

When it is not sure, it shows the chat up to five Work Codes, most likely first, each with the one command that
sets it. `lead_router.py rows` lists them all. They live in `.claude/router/rows.json`: you can change the words,
skills or seat of a Work Code. Keep the codes as they are, and give a new kind of work the next code.

## Switch Jev on or off

Jev is a small model from [TypeSafe](https://typesafe.ai) that answers questions like "which of these Work Codes is
this request?" The router works without it. With it, the router can also place a request whose words match no Work
Code.

- **On:** put your TypeSafe key in your Claude Code user settings (`~/.claude/settings.json`), so every chat's hooks
  see it:

  ```json
  { "env": { "TYPESAFE_API_KEY": "<your key>" } }
  ```

  The installer never writes a key anywhere. Keep the key out of any project file you commit.
- **Off:** remove that line. With no key, nothing is sent anywhere.
- **What is sent** while it is on: the first 600 characters of each request, until the chat has a lead, and the
  descriptions of the Work Codes, to TypeSafe's API over HTTPS. A stamped order sends nothing.

## Switch the guard

The guard checks, before an edit or a helper, that the chat has a lead, has read its seat file and has loaded its
Work Code's skills.

- **advise** (the default): it tells the chat what is missing, once, and refuses nothing.
- **enforce:** edits and helpers are refused until the list is done, and a reply is held once if it is not. Turn it
  on in your project's `.claude/settings.json`:

  ```json
  { "env": { "AGENT_ORG_GUARD": "enforce" } }
  ```

  Remove the line to go back to advise.

Either way, if anything goes wrong inside a hook, it lets the chat carry on: the router can never stop your work.

One thing advise does not cover: `path_guard.py`, the org's own path guard (unchanged from the public pack), still
refuses a write when an agent's claim on a path belongs to a department that does not own that path. It is the one
check that can refuse in advise mode.

## Check it

```
python .claude/router/lead_router.py selftest
```

It runs in a temporary folder with Jev off and prints one line per check and a summary line.

## Feedback

The question this beta asks: does the router pick the right person and skills for your request? When it does not,
tell us on GitHub Issues, through December 31, 2026 (the review window). This beta is here so we can learn whether it
helps people with their own setups. Please open an issue on
[GitHub Issues](https://github.com/wilson-works/agent-org-beta/issues): what you tried, what the router picked, what
you expected, and the `selftest` summary line. Requests for new Work Codes are welcome too.

## Credits

Made by [WilsonWorks](https://github.com/wilson-works). Released under the MIT licence (`LICENSE`).
