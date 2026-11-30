"""The router's self-check (Agent Org router, BETA): `lead_router.py selftest`.

Runs in a temporary project, home and state folder, with TYPESAFE_API_KEY removed, so Jev is off and nothing is sent
anywhere. The Jev path is checked with a stand-in answer and with an endpoint that refuses at once. Prints one line per
check and a summary line. Exit 0 when every check passed.
"""
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout

import router_jev as J

HERE = pathlib.Path(__file__).resolve().parent
SECRET = "selftest-not-a-real-key-" + os.urandom(6).hex()   # made at run time, so no file holds it
SCREEN = "The signup button is cut off on the mobile layout and the CSS looks wrong"


def run(fn, payload):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(payload)
    return buf.getvalue()


def cli(R, args, stdin=None, env=None):
    r = subprocess.run([sys.executable, "-I", str(HERE / "lead_router.py")] + args, input=(stdin or "").encode(),
                       capture_output=True, env=dict(os.environ, **(env or {})), timeout=30)
    return r.returncode, r.stdout.decode("utf-8", "replace").strip()


def seat_source(R):
    for d in [HERE.parent / "agents"] + R.agent_dirs():
        if (d / "cto-james.md").is_file():
            return d
    return None


def fake_workspace(root):
    (root / ".claude" / "hooks").mkdir(parents=True)
    (root / "src" / "server").mkdir(parents=True)
    (root / ".claude" / "hooks" / "callsign.js").write_text(
        "const fs=require('fs'),path=require('path');module.exports={onSessionStart(home,p,m,env){"
        "fs.mkdirSync(home,{recursive:true});fs.writeFileSync(path.join(home,'book.json'),"
        "JSON.stringify({sid:p.session_id,machine:m,seat:env.WORKSPACE_SEAT}));return 'Cedar';}};", encoding="utf-8")
    (root / "src" / "server" / "home.js").write_text(
        f"module.exports={{homeDir:()=>{json.dumps(str(root / 'home'))}}};", encoding="utf-8")
    (root / "src" / "server" / "geography.js").write_text("module.exports={thisMachine:()=>'DESK'};", encoding="utf-8")


def main(R, argv):
    keep_env = {k: os.environ.get(k) for k in ("TYPESAFE_API_KEY", "CLAUDE_PROJECT_DIR", "HOME", "USERPROFILE",
                                               "AGENT_ORG_GUARD", "AGENT_ORG_WORKSPACE", "AGENT_ORG_ROUTER_STATE")}
    keep = (R.STATE, J.ask, J.ENDPOINT)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="agent-org-router-"))
    proj, home = tmp / "project", tmp / "home"
    results, skipped = [], [0]

    def check(label, ok, note=""):
        results.append(bool(ok))
        print(f"{'PASS' if ok else 'FAIL'}  {label}{('  -- ' + str(note)) if note and not ok else ''}")

    def skip(label, why):
        skipped[0] += 1
        print(f"SKIP  {label}  -- {why}")

    try:
        os.environ.pop("TYPESAFE_API_KEY", None)
        os.environ.pop("AGENT_ORG_GUARD", None)
        os.environ.pop("AGENT_ORG_WORKSPACE", None)
        src = seat_source(R)
        (proj / ".claude" / "agents").mkdir(parents=True)
        home.mkdir()
        for p in (src.glob("*.md") if src else []):
            shutil.copyfile(p, proj / ".claude" / "agents" / p.name)
        for s in ("design", "review-ui"):
            (proj / ".claude" / "skills" / s).mkdir(parents=True)
            (proj / ".claude" / "skills" / s / "SKILL.md").write_text(f"---\nname: {s}\n---\n", encoding="utf-8")
        os.environ.update(CLAUDE_PROJECT_DIR=str(proj), HOME=str(home), USERPROFILE=str(home),
                          AGENT_ORG_ROUTER_STATE=str(tmp / "state"))
        R.STATE = tmp / "state"
        M = R.load(fresh=True)
        rows = M["rows"]

        # the table
        nums = [r["num"] for r in rows]
        check(f"the table has 15 to 25 rows ({len(rows)})", 15 <= len(rows) <= 25)
        check("row numbers run K001 onward, once each", nums == [f"K{i:03d}" for i in range(1, len(rows) + 1)])
        check("every row has a seat with an agent file, says, not for, words",
              src and all((src / f"{r['lead']}.md").is_file() and r.get("says") and r.get("not_for") and r.get("words")
                          and r["family"] in M["families"] for r in rows))
        bad_rx = [rx for r in rows for rx in r["words"] if not _compiles(rx)]
        check("every word pattern compiles", not bad_rx, bad_rx)

        # Jev off: words, the chat's pick
        check("Jev is off with no key", not J.on())
        tr = tmp / "t1.jsonl"
        tr.write_text("", encoding="utf-8")
        out = run(R.route, {"session_id": "s1", "prompt": SCREEN,
                            "transcript_path": str(tr)})
        rec = R.load_rec("s1")
        check("Jev off: words pick K001 screen and its lead", rec.get("lead") == "head-frontend-gavin"
              and rec.get("rows") == ["screen"] and rec.get("picked_by") == "words" and "K001" in out, rec)
        check("Jev off: no office found, so no tag", rec.get("office_name") is None and R.workspace() is None)
        out = run(R.route, {"session_id": "s5", "prompt": "Look at the login session and the queries it runs"})
        rec = R.load_rec("s5")
        n_run = out.count("  run: ")
        check("Jev off and unsure: the chat is shown up to five rows, each with its command",
              not rec.get("lead") and 2 <= len(rec.get("candidates") or []) <= 5 and n_run == len(rec["candidates"]),
              (rec, n_run))
        code, out = cli(R, ["set", "--row", "K006", "--session", "s5", "--why", "the queries"])
        rec = R.load_rec("s5")
        check("the chat's pick: set --row K006 sets the row and its lead", code == 0 and rec.get("lead") ==
              "head-database-diana" and rec.get("rows") == ["data"] and rec.get("picked_by") == "chat"
              and rec.get("why") == "the queries", (code, rec))
        code, out = cli(R, ["set", "--row", "K404", "--session", "s5", "--why", "x"])
        check("set --row with a row that does not exist is refused", code == 2)
        run(R.route, {"session_id": "s6", "prompt": "Diana leads: tidy up the migration folder"})
        rec = R.load_rec("s6")
        check("a named seat leads", rec.get("lead") == "head-database-diana" and rec.get("picked_by") == "named", rec)
        out = run(R.route, {"session_id": "s7", "prompt": "Gavin leads this one, please take it from here"})
        rec = R.load_rec("s7")
        check("a named seat with no row: the row is asked for", rec.get("lead") == "head-frontend-gavin"
              and rec.get("row_unset") and "the row is not" in out, rec)
        code, _ = cli(R, ["set", "--row", "K004", "--session", "s2", "--why", "server work"])
        rec = R.load_rec("s2")
        check("a skill the row names but is not installed is listed, never demanded",
              rec.get("missing_skills") == ["smoke-check"] and rec.get("skills") == [], rec)

        # the stamp
        calls = []
        J.ask = lambda text, rows_, **k: calls.append(text) or None
        os.environ["TYPESAFE_API_KEY"] = SECRET
        run(R.route, {"session_id": "s8", "prompt": "ROUTE: K011 · SEAT: head-qa-rachel\nWrite the tests for the cart"})
        rec = R.load_rec("s8")
        check("a stamped order is routed by its stamp, and Jev is not asked", rec.get("lead") == "head-qa-rachel"
              and rec.get("rows") == ["tests"] and rec.get("picked_by") == "stamp" and not calls, (rec, calls))
        out = run(R.route, {"session_id": "s9", "prompt": "ROUTE: K099 · SEAT: head-qa-rachel\nDo the thing"})
        check("a stamp naming no row is refused with the nearest rows", not R.load_rec("s9").get("lead")
              and "refused" in out and "K023" in out, out[:200])
        os.environ.pop("TYPESAFE_API_KEY", None)
        code, out = cli(R, ["stamp", "K001"])
        check("stamp prints one stamp line", code == 0 and out == "ROUTE: K001 · SEAT: head-frontend-gavin", out)
        code, out = cli(R, ["stamp", "plan", "--second", "K015"])
        check("stamp with a second row", code == 0 and out == "ROUTE: K017 · SEAT: cto-james · ROUTE2: K015", out)
        code, _ = cli(R, ["stamp", "K999"])
        check("stamp for a row that does not exist is refused", code == 2)
        code, out = cli(R, ["rows"])
        check("rows lists every row", code == 0 and all(r["num"] in out for r in rows))

        # Jev on: a stand-in answer, then an endpoint that refuses
        os.environ["TYPESAFE_API_KEY"] = SECRET
        J.ask = lambda text, rows_, **k: {"kind": {"choice": "data", "confidence": 0.92,
                                                   "probabilities": {"data": 0.92, "server": 0.05}}}
        run(R.route, {"session_id": "j1", "prompt": "Make the thing from yesterday better please"})
        rec = R.load_rec("j1")
        check("Jev on and sure: its row leads", rec.get("lead") == "head-database-diana" and rec.get("picked_by") ==
              "jev", rec)
        J.ask = lambda text, rows_, **k: {"kind": {"choice": "api", "confidence": 0.4,
                                                   "probabilities": {"api": 0.4, "mcp-server": 0.35, "server": 0.1}}}
        out = run(R.route, {"session_id": "j2", "prompt": "Make the thing from yesterday better please"})
        rec = R.load_rec("j2")
        check("Jev on and unsure: up to five rows, Jev's most likely first", not rec.get("lead") and
              (rec.get("candidates") or [None])[0] == "api" and len(rec["candidates"]) <= 5, rec)
        J.ask, J.ENDPOINT = keep[1], "https://127.0.0.1:9/v1/systemone"
        check("Jev unreachable: ask() returns nothing", J.ask("a button", rows, timeout_s=1.0) is None)
        run(R.route, {"session_id": "j3", "prompt": SCREEN})
        check("Jev unreachable: the words still route", R.load_rec("j3").get("lead") == "head-frontend-gavin")
        os.environ.pop("TYPESAFE_API_KEY", None)

        # the guard
        out = run(R.guard, {"session_id": "s1", "tool_name": "Edit", "transcript_path": str(tr)})
        check("advise (the default): says what is missing and refuses nothing", "additionalContext" in out and
              "permissionDecision" not in out and "seat file" in out, out[:200])
        check("advise: the same reminder is not repeated", run(R.guard, {"session_id": "s1", "tool_name": "Edit",
                                                                         "transcript_path": str(tr)}) == "")
        os.environ["AGENT_ORG_GUARD"] = "enforce"
        out = run(R.guard, {"session_id": "s1", "tool_name": "Write", "transcript_path": str(tr)})
        check("enforce: an edit waits for the load list", '"deny"' in out, out[:200])
        out = run(R.guard, {"session_id": "nobody", "tool_name": "Agent", "transcript_path": str(tr)})
        check("enforce: a chat with no lead cannot start a helper", '"deny"' in out, out[:200])
        out = run(R.stop, {"session_id": "s1", "transcript_path": str(tr)})
        check("enforce: a reply is held once while the list is unfinished", '"block"' in out and
              run(R.stop, {"session_id": "s1", "transcript_path": str(tr)}) == "")
        seat = (proj / ".claude" / "agents" / "head-frontend-gavin.md").as_posix()
        tr.write_text("\n".join([json.dumps({"x": {"name": "Read", "input": {"file_path": seat}}}, separators=(",", ":")),
                                 '{"name":"Skill","input":{"skill":"design"}}',
                                 '{"name":"Skill","input":{"skill":"review-ui"}}']) + "\n", encoding="utf-8")
        out = run(R.guard, {"session_id": "s1", "tool_name": "Edit", "transcript_path": str(tr)})
        check("enforce: once the seat file is read and the skills loaded, the edit goes ahead",
              out == "" and R.load_rec("s1").get("cleared"), out[:200])
        out = run(R.guard, {"session_id": "s1", "tool_name": "Edit", "agent_id": "a1"})
        check("a helper is never held", out == "")
        os.environ.pop("AGENT_ORG_GUARD", None)
        check("advise: a reply is never held", run(R.stop, {"session_id": "s6"}) == "")
        out = run(R.resumed, {"session_id": "s1", "source": "compact"})
        check("after a summary the load list is shown again and must be redone", "SessionStart" in out
              and not R.load_rec("s1").get("cleared"))
        run(R.route, {"session_id": "h1", "prompt": "The signup button is cut off", "agent_id": "a1"})
        check("a helper's prompt is never routed", R.load_rec("h1") == {})

        # hooks never stop a chat
        bad = tmp / "broken-rows.json"
        bad.write_text("{not json", encoding="utf-8")
        ok = all(cli(R, [m], "{not json") == (0, "") for m in ("route", "guard", "stop", "resumed"))
        ok = ok and all(cli(R, [m], json.dumps({"session_id": "e1", "prompt": "a button", "tool_name": "Edit"}),
                            {"AGENT_ORG_ROWS": str(bad)})[0] == 0 for m in ("route", "guard", "stop", "resumed"))
        check("any error in a hook exits 0 (broken input, broken table)", ok)
        logged = (tmp / "state" / "router.jsonl").read_text(encoding="utf-8")
        check("the log holds names and counts, never the prompt's text", "signup" not in logged and "migration" not in
              logged)

        # the office tag
        if shutil.which("node"):
            ws = tmp / "workspace"
            fake_workspace(ws)
            os.environ["AGENT_ORG_WORKSPACE"] = str(ws)
            out = run(R.route, {"session_id": "w1", "prompt": SCREEN})
            bk = ws / "home" / "book.json"
            book = json.loads(bk.read_text(encoding="utf-8")) if bk.is_file() else {}
            check("a Workspace office found: the chat's seat goes to the office", R.load_rec("w1").get("office_name")
                  == "Cedar" and book.get("seat") == "head-frontend-gavin" and "Cedar" in out, book)
            os.environ.pop("AGENT_ORG_WORKSPACE", None)
        else:
            skip("a Workspace office found: the chat's seat goes to the office", "node is not installed")

        # the installer, when this is the repo (it is not copied into a project)
        inst = HERE.parent.parent.parent / "install.py"
        if inst.is_file():
            installer_checks(check, inst, tmp)
        else:
            skip("the installer", "install.py is not beside this copy (an installed project)")
    finally:
        R.STATE, J.ask, J.ENDPOINT = keep
        for k, v in keep_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        R.load(fresh=True)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest: {sum(results)} of {len(results)} passed, {skipped[0]} skipped "
          f"(Jev off: no TYPESAFE_API_KEY; the Jev path used a stand-in and a refusing endpoint)")
    return 0 if all(results) else 1


def _compiles(rx):
    import re
    try:
        re.compile(rx)
        return True
    except re.error:
        return False


def installer_checks(check, inst, tmp):
    p = tmp / "installee"
    (p / ".claude" / "agents").mkdir(parents=True)
    mine = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}]}}
    (p / ".claude" / "settings.json").write_text(json.dumps(mine), encoding="utf-8")
    (p / ".claude" / "agents" / "cto-james.md").write_text("mine", encoding="utf-8")

    def tree():
        return {f.relative_to(p).as_posix(): f.read_bytes() for f in p.rglob("*") if f.is_file()}

    def go(args, stdin=""):
        env = dict(os.environ, TYPESAFE_API_KEY=SECRET)
        return subprocess.run([sys.executable, "-I", str(inst), "--project", str(p)] + args, input=stdin.encode(),
                              capture_output=True, env=env, timeout=60)

    before = tree()
    r = go(["--dry-run"])
    check("installer: a dry run shows the plan and changes nothing", r.returncode == 0 and tree() == before
          and b"+ .claude/router/lead_router.py" in r.stdout, r.stdout[-300:])
    r = go([], "no\n")
    check("installer: anything but yes changes nothing", r.returncode == 1 and tree() == before)
    r = go(["--yes"])
    s = json.loads((p / ".claude" / "settings.json").read_text(encoding="utf-8"))
    cmds = [h["command"] for ev in s["hooks"].values() for e in ev for h in e["hooks"]]
    check("installer: adds its five hook entries and keeps yours", r.returncode == 0 and "echo mine" in cmds
          and len(cmds) == 6, cmds)
    check("installer: keeps a file of yours", (p / ".claude" / "agents" / "cto-james.md").read_text() == "mine")
    go(["--yes"])
    s2 = json.loads((p / ".claude" / "settings.json").read_text(encoding="utf-8"))
    check("installer: a second run adds nothing twice", s2 == s)
    check("installer: the key is never written to a file", not any(SECRET.encode() in b for b in tree().values()))
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(p))
    env.pop("TYPESAFE_API_KEY", None)
    r = subprocess.run([sys.executable, "-I", str(p / ".claude" / "router" / "lead_router.py"), "route"],
                       input=json.dumps({"session_id": "i1", "prompt": SCREEN})
                       .encode(), capture_output=True, env=env, timeout=30)
    check("installer: the installed router routes", r.returncode == 0 and b"K001" in r.stdout, r.stdout[:200])
