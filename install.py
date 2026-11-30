"""Install the Agent Org beta into a project (BETA).

    python install.py [--project <folder>] [--dry-run] [--yes]

It shows its plan first and changes nothing until you type yes (or pass --yes after reading the plan).
It copies the 18 agent files, the comms bus, the path guard and the router into <project>/.claude/, keeping every file
of yours that is already there, and adds its hook entries to <project>/.claude/settings.json without removing or
changing any entry that is there. It never writes a key: Jev's key is a user setting you add yourself (README).
Marks: + added, = already there, ! yours and kept.
"""
import json
import os
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "skills" / "agent-org"
ROUTER_FILES = ("lead_router.py", "router_jev.py", "router_selftest.py", "office_tag.js", "rows.json")
GUARD_TOOLS = "Write|Edit|MultiEdit|NotebookEdit|Agent|Task"


def copies(project):
    c = project / ".claude"
    out = [(p, c / "agents" / p.name) for p in sorted((SRC / "agents").glob("*.md"))]
    out += [(SRC / "comms" / n, c / "comms" / n) for n in ("comms.py", "schema.sql")]
    out += [(SRC / "hooks" / "path_guard.py", c / "hooks" / "path_guard.py"),
            (SRC / "org.config.example.json", c / "agents" / "org.config.json")]
    out += [(SRC / "router" / n, c / "router" / n) for n in ROUTER_FILES]
    out += [(p, c / "skills" / "agent-org" / p.name) for p in (SRC / "SKILL.md",)]
    return out


def hook_entries(project):
    """(event, matcher, command, script, mode) for each hook this installer adds."""
    py = sys.executable.replace("\\", "/")
    r = str(project / ".claude" / "router" / "lead_router.py").replace("\\", "/")
    g = str(project / ".claude" / "hooks" / "path_guard.py").replace("\\", "/")
    return [("UserPromptSubmit", None, f'"{py}" -I "{r}" route', "lead_router.py", "route"),
            ("PreToolUse", GUARD_TOOLS, f'"{py}" -I "{r}" guard', "lead_router.py", "guard"),
            ("PreToolUse", "Write|Edit|MultiEdit", f'"{py}" -I "{g}"', "path_guard.py", ""),
            ("Stop", None, f'"{py}" -I "{r}" stop', "lead_router.py", "stop"),
            ("SessionStart", "compact|resume", f'"{py}" -I "{r}" resumed', "lead_router.py", "resumed")]


def has_hook(settings, event, script, mode):
    """True when an entry for this event already runs the same script in the same mode (any path or interpreter)."""
    for e in (settings.get("hooks") or {}).get(event) or []:
        for h in (e.get("hooks") or []) if isinstance(e, dict) else []:
            c = str(h.get("command") or "") if isinstance(h, dict) else ""
            if script in c and (not mode or c.split()[-1] == mode):
                return True
    return False


def plan(project):
    steps = []
    for src, dst in copies(project):
        if not dst.exists():
            steps.append(("+", src, dst))
        elif dst.read_bytes() == src.read_bytes():
            steps.append(("=", src, dst))
        else:
            steps.append(("!", src, dst))
    sp = project / ".claude" / "settings.json"
    try:
        settings = json.loads(sp.read_text(encoding="utf-8")) if sp.is_file() else {}
        if not isinstance(settings, dict):
            raise ValueError("not a JSON object")
    except Exception as e:
        return steps, None, f"{sp} cannot be read as JSON ({type(e).__name__}); fix it first. Nothing was changed."
    hooks = [("=" if has_hook(settings, ev, sc, mo) else "+", ev, m, cmd) for ev, m, cmd, sc, mo in hook_entries(project)]
    return steps, (settings, hooks), None


def show(project, steps, hooks):
    print(f"Agent Org beta: the plan for {project}")
    for mark, _src, dst in steps:
        note = {"+": "", "=": "", "!": "  (yours, kept; delete it first to take the new one)"}[mark]
        print(f"  {mark} {dst.relative_to(project).as_posix()}{note}")
    print(f"  hooks in .claude/settings.json (existing entries are never removed or changed):")
    for mark, ev, m, cmd in hooks:
        print(f"  {mark} {ev}{' [' + m + ']' if m else ''}: {cmd}")
    ws = next((p for p in (project / "50-AI" / "workspace", project)
               if (p / ".claude" / "hooks" / "callsign.js").is_file()), None)
    print("  Workspace office: " + (f"found at {ws}; the office will show each chat's lead seat." if ws else
                                    "none found; the office tag is skipped."))
    print("  Jev: " + ("on (TYPESAFE_API_KEY is set for you)." if os.environ.get("TYPESAFE_API_KEY") else
                       "off (no TYPESAFE_API_KEY); the router uses the words. README says how to turn it on.")
          + " This installer never writes a key.")
    print("  Guard: advise (it reminds, refuses nothing). README says how to switch it to enforce.")


def apply(project, steps, settings, hooks):
    for mark, src, dst in steps:
        if mark == "+":
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    todo = [(ev, m, cmd) for mark, ev, m, cmd in hooks if mark == "+"]
    if todo:
        sp = project / ".claude" / "settings.json"
        h = settings.setdefault("hooks", {})
        for ev, m, cmd in todo:
            entry = {"hooks": [{"type": "command", "command": cmd, "timeout": 10}]}
            if m:
                entry = {"matcher": m, **entry}
            h.setdefault(ev, []).append(entry)
        sp.parent.mkdir(parents=True, exist_ok=True)
        if sp.is_file():
            shutil.copyfile(sp, sp.with_name("settings.json.before-agent-org"))
        tmp = sp.with_name("settings.json.tmp")
        tmp.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, sp)
    added = sum(1 for s in steps if s[0] == "+") + len(todo)
    print(f"Done: {added} added, {sum(1 for s in steps if s[0] != '+') + len(hooks) - len(todo)} already there or "
          f"kept. Open a new chat in the project so the hooks load. Check it with: "
          f'"{sys.executable}" -I .claude/router/lead_router.py selftest')


def main(argv):
    if "--project" in argv and (argv.index("--project") + 1 >= len(argv) or argv[argv.index("--project") + 1].startswith("--")):
        print("Usage: python install.py [--project <folder>] [--dry-run] [--yes]  (--project needs a folder). "
              "Nothing was changed.")
        return 2
    project = pathlib.Path(argv[argv.index("--project") + 1] if "--project" in argv else os.getcwd()).resolve()
    if not project.is_dir():
        print(f"No folder {project}. Nothing was changed.")
        return 2
    steps, got, err = plan(project)
    if err:
        print(err)
        return 2
    settings, hooks = got
    show(project, steps, hooks)
    if "--dry-run" in argv:
        print("Dry run: nothing was changed.")
        return 0
    if "--yes" not in argv:
        try:
            answer = input("Make these changes? Type yes: ").strip().lower()
        except EOFError:
            answer = ""
        if answer != "yes":
            print("Nothing was changed.")
            return 1
    apply(project, steps, settings, hooks)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
