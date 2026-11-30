"""Agent Org router (BETA): the lead seat and the load list for every chat, read from a numbered row table.

Modes (argv[1]):
  route     UserPromptSubmit hook. A chat with no lead gets one, in this order: an order's stamp
            (ROUTE: K001 · SEAT: head-frontend-gavin), a seat the person names ("Gavin leads"), a typed /skill,
            Jev (only when TYPESAFE_API_KEY is set), the words. When it is unsure, the chat is shown up to five rows
            and runs `set --row` for the one that fits.
  guard     PreToolUse hook. advise (the default) says what the load list still lacks and refuses nothing.
            enforce (AGENT_ORG_GUARD=enforce) refuses edits and helpers until the row is set, the seat file is read
            and the row's installed skills are loaded.
  stop      Stop hook. enforce only: holds a reply once while the load list is unfinished.
  resumed   SessionStart hook (compact, resume): repeats the load list after a summary.
  rows [--family F]                          the table, by family
  stamp <row> [--seat S] [--second <row>]    one stamp line for an order
  set <seat> | set --row <row> --session <id> --why "..."   the chat sets or corrects its lead or row
  selftest                                   checks in a temporary folder (router_selftest.py)

State: state/<session>.json and state/router.jsonl (names and counts only, never a prompt's text).
Any error in a hook mode exits 0, so the router can never stop a chat.
"""
import difflib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                       # python -I drops the script's folder from sys.path
import router_jev as J  # noqa: E402

ROWS_FILE = pathlib.Path(os.environ.get("AGENT_ORG_ROWS") or HERE / "rows.json")
STATE = pathlib.Path(os.environ.get("AGENT_ORG_ROUTER_STATE") or HERE / "state")
TAG_JS = HERE / "office_tag.js"
EDIT_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
HELPER_TOOLS = ("Agent", "Task")
JUNIORS = {"head-frontend-gavin": ["junior-frontend-ava", "junior-frontend-kai"],
           "head-backend-cindy": ["junior-backend-marcus", "junior-backend-priya"],
           "head-database-diana": ["junior-database-leo", "junior-database-nora"],
           "head-qa-rachel": ["junior-qa-owen", "junior-qa-maya"],
           "head-api-josh": ["junior-api-felix", "junior-api-zara"]}
HEADS = list(JUNIORS)
NUM = re.compile(r"k0*(\d{1,4})", re.I)
ROUTE_LINE = re.compile(r"^[\s>*`_#|-]*ROUTE:[^\n]*", re.I | re.M)
ROUTE2_LINE = re.compile(r"^[\s>*`_#|-]*ROUTE2:[^\n]*", re.I | re.M)
TOKEN = r"\s*[`*_\"']*([^\s`*_\"'·|;,]+)"
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
READ_USE = re.compile(r'"name":"Read","input":\{"file_path":"((?:[^"\\]|\\.)*)"')
SKILL_USE = re.compile(r'"name":"Skill","input":\{"skill":"([^"]+)"')
SLASH_USE = re.compile(r'"(?:content|text)":"<command-name>/([A-Za-z0-9:_.-]+)</command-name>')
BOUNDARY = ('"subtype":"compact_boundary"', '"isCompactSummary":true')
NOT_PERSON = ("<task-notification>", "<cross-session-message")
SHORT_REPLY = re.compile(r"\s*(yes|yep|ok(ay)?|go( on| ahead)?|continue|do it|sounds good|thanks?( you)?|y)\W*\s*", re.I)


# ----------------------------------------------------------------------------------------------------- the table
_M = None


def load(fresh=False):
    global _M
    if _M is None or fresh:
        raw = json.loads(ROWS_FILE.read_text(encoding="utf-8"))
        rows = raw["rows"]
        _M = {"rows": rows, "row": {r["id"]: r for r in rows}, "bars": raw.get("bars") or {},
              "families": raw.get("families") or list(dict.fromkeys(r["family"] for r in rows))}
    return _M


def bar(name, default):
    try:
        return float(load()["bars"].get(name, default))
    except Exception:
        return default


def row_key(x):
    """The row's name for a number (K001, k1) or a name; None when no row has it."""
    s = str(x or "").strip().strip("`*.,;:()[]").lower()
    m = NUM.fullmatch(s)
    if m:
        n = int(m.group(1))
        return next((r["id"] for r in load()["rows"] if int(r["num"][1:]) == n), None)
    return s if s in load()["row"] else None


def num_of(k):
    return (load()["row"].get(k) or {}).get("num")


def near_rows(x, n=3):
    s = str(x or "").strip().lower()
    rows = load()["rows"]
    m = NUM.fullmatch(s)
    if m:
        got = sorted(rows, key=lambda r: abs(int(r["num"][1:]) - int(m.group(1))))[:n]
    else:
        got = [load()["row"][k] for k in difflib.get_close_matches(s, [r["id"] for r in rows], n=n, cutoff=0.3)]
    return [f"{r['num']} {r['id']}" for r in got]


def row_text(k):
    r = load()["row"][k]
    return f"{r['num']} {k} (lead {r['lead']}): {r['says']}" + (f" (not for: {r['not_for']})" if r.get("not_for") else "")


# ------------------------------------------------------------------------------------------- seats and the disk
def project():
    env = str(os.environ.get("CLAUDE_PROJECT_DIR") or "").strip()
    return pathlib.Path(env) if env else HERE.parent.parent     # <project>/.claude/router/


def agent_dirs():
    return [project() / ".claude" / "agents", pathlib.Path.home() / ".claude" / "agents"]


def seat_file(seat):
    for d in agent_dirs():
        p = d / f"{seat}.md"
        if p.is_file():
            return str(p).replace("\\", "/")
    return None


def seats():
    """Every seat key with an agent file, from the project and the user folder."""
    out = set()
    for d in agent_dirs():
        if d.is_dir():
            out |= {p.stem for p in d.glob("*.md") if re.fullmatch(r"[a-z0-9-]+", p.stem)}
    return out | {r["lead"] for r in load()["rows"]}


def seat_names():
    """First names (gavin) and keys (head-frontend-gavin) -> key; a first name two seats share is left out."""
    names, dup = {}, set()
    for s in seats():
        first = s.split("-")[-1]
        if first in names and names[first] != s:
            dup.add(first)
        names[first] = s
        names[s] = s
    return {k: v for k, v in names.items() if k not in dup}


def seat_key(x):
    return seat_names().get(str(x or "").strip().strip("`*.,;:()[]").lower())


def who(seat):
    return str(seat).split("-")[-1].capitalize()


def skill_installed(name):
    if ":" in name:                                     # a plugin skill: the router cannot see plugins, so trust it
        return True
    return any((d / ".claude" / "skills" / name / "SKILL.md").is_file() for d in (project(), pathlib.Path.home()))


def guard_mode():
    return "enforce" if str(os.environ.get("AGENT_ORG_GUARD") or "").strip().lower() == "enforce" else "advise"


def cmd():
    return f'"{sys.executable}" -I "{str(HERE / "lead_router.py")}"'.replace("\\", "/")


def now_txt():
    return time.strftime("%Y-%m-%d %H:%M")


def sid_of(d):
    s = str(d.get("session_id") or "")
    return s if re.fullmatch(r"[A-Za-z0-9-]{1,80}", s) else ""


def log(row):
    try:
        ensure_state()
        with open(STATE / "router.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(dict({"t": now_txt()}, **row)) + "\n")
    except Exception:
        pass


def ensure_state():
    if not STATE.is_dir():
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / ".gitignore").write_text("*\n", encoding="utf-8")


def load_rec(sid):
    p = STATE / f"{sid}.json"
    if not p.is_file():
        return {}
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
        return rec if isinstance(rec, dict) else {"_bad": True}
    except Exception:
        return {"_bad": True}


def save_rec(sid, rec):
    if rec.get("_bad"):
        return
    ensure_state()
    p = STATE / f"{sid}.json"
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rec), encoding="utf-8")
    os.replace(tmp, p)


def emit(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


# ---------------------------------------------------------------------------------------------- the office tag
def workspace():
    """A WilsonWorks Workspace folder with its office, or None (then the tag is skipped silently)."""
    env = str(os.environ.get("AGENT_ORG_WORKSPACE") or "").strip()
    for p in ([pathlib.Path(env)] if env else [project() / "50-AI" / "workspace", project()]):
        if (p / ".claude" / "hooks" / "callsign.js").is_file() and (p / "src" / "server" / "home.js").is_file():
            return p
    return None


def tag(sid, seat, transcript):
    ws = workspace()
    if not ws or not shutil.which("node"):
        return None
    try:
        args = ["node", str(TAG_JS), str(ws), sid, seat] + ([transcript] if transcript else [])
        r = subprocess.run(args, capture_output=True, text=True, timeout=4)
        return json.loads(r.stdout or "{}").get("name") or None
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------- the stamp
def _token(rx, line):
    m = re.search(rx + TOKEN, line, re.I)
    return m.group(1).strip(".,;:") if m else None


def read_stamp(text):
    """None when there is no ROUTE: line. Else {rows, seat, bad}; bad names the nearest IDs."""
    t = REMINDER.sub(" ", str(text or ""))
    m = ROUTE_LINE.search(t)
    if not m:
        return None
    line = m.group(0)
    raw_row, raw_seat, raw_two = _token(r"ROUTE:", line), _token(r"SEAT:", line), _token(r"ROUTE2:", line)
    if raw_two is None:
        m2 = ROUTE2_LINE.search(t)
        raw_two = _token(r"ROUTE2:", m2.group(0)) if m2 else None
    bad, rows, seat = [], [], None
    for raw in [raw_row] + ([raw_two] if raw_two else []):
        k = row_key(raw)
        if k:
            rows.append(k)
        else:
            bad.append(f"row {raw or '(empty)'} does not exist (nearest: {', '.join(near_rows(raw)) or 'none'})")
    if raw_seat is not None:
        seat = seat_key(raw_seat)
        if not seat:
            near = difflib.get_close_matches(raw_seat.lower(), sorted(seats()), n=3, cutoff=0.3)
            bad.append(f"seat {raw_seat} does not exist (nearest: {', '.join(near) or 'none'})")
    near = [n.split()[1] for raw in [raw_row, raw_two] if raw and not row_key(raw) for n in near_rows(raw)]
    return {"rows": list(dict.fromkeys(rows)), "seat": seat, "bad": "; ".join(bad), "near": near}


def stamp_line(row, seat=None, second=None):
    k = row_key(row)
    if not k:
        raise ValueError(f"no row {row} (nearest: {', '.join(near_rows(row)) or 'none'}); `rows` lists them")
    s = seat_key(seat) if seat else load()["row"][k]["lead"]
    if not s:
        raise ValueError(f"no seat {seat}; the seats are the agent files in .claude/agents")
    line = f"ROUTE: {num_of(k)} · SEAT: {s}"
    if second:
        k2 = row_key(second)
        if not k2:
            raise ValueError(f"no row {second} (nearest: {', '.join(near_rows(second)) or 'none'})")
        if k2 != k:
            line += f" · ROUTE2: {num_of(k2)}"
    return line


# ---------------------------------------------------------------------------------------------- the decision
def word_scores(text):
    out = {}
    for r in load()["rows"]:
        n = 0
        for rx in r.get("words") or []:
            try:
                n += 1 if re.search(rx, text, re.I) else 0
            except re.error:
                pass
        out[r["id"]] = n
    return out


def named_seat(text):
    """A seat the person names as the lead, in their own words (not inside a code block)."""
    names = seat_names()
    if not names:
        return None
    t = re.sub(r"```.*?(```|$)", " ", REMINDER.sub(" ", str(text or "")), flags=re.S)[:600]
    n = "(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + ")"
    for p in (rf"\bload\s+(?:in\s+)?{n}\s+as\s+(?:the\s+)?lead\b", rf"\b{n}\s+(?:as|is|should\s+be)\s+(?:the\s+)?lead\b",
              rf"\b{n}\s+leads\b", rf"\blead\s+(?:seat|session)\s+is\s+{n}\b", rf"^\s*you are\s+{n}\b"):
        m = re.search(p, t, re.I | re.M)
        if m:
            return names[m.group(1).lower()]
    return None


def slashes(prompt):
    out = re.findall(r"<command-name>/([A-Za-z0-9:_.-]+)</command-name>", prompt)
    m = re.match(r"\s*/([A-Za-z][A-Za-z0-9:_.-]+)\b", prompt)
    return out + ([m.group(1)] if m else [])


def decide(text, jev, slash=()):
    """-> (rows, picked_by, candidates). rows is [] when unsure; candidates are up to five rows, most likely first."""
    M = load()
    scores = word_scores(text)
    top = max(scores.values() or [0])
    best = [k for k, v in scores.items() if v == top and top > 0]
    likely = [k for k, v in sorted(scores.items(), key=lambda kv: -kv[1]) if v > 0]
    for s in slash:
        hit = [r["id"] for r in M["rows"] if s.split(":")[-1] in r.get("skills", [])]
        if 0 < len(hit) <= 3:
            return [hit[0]], "slash", []
    if jev and isinstance(jev.get("kind"), dict):
        probs = sorted((jev["kind"].get("probabilities") or {}).items(), key=lambda kv: -float(kv[1]))
        k1, c1 = jev["kind"].get("choice"), float(jev["kind"].get("confidence") or 0)
        likely = list(dict.fromkeys([k for k, _ in probs if k in M["row"]] + likely))
        if k1 in M["row"] and c1 >= bar("jev_kind", 0.75):
            return [k1], "jev", []
        if k1 in M["row"] and len(best) == 1 and best[0] == k1 and top >= bar("words_min", 2):
            return [k1], "jev+words", []
        if k1 not in M["row"] and len(best) == 1 and top >= bar("words_min", 2):
            return best, "words", []
        return [], None, likely[:5]
    if len(best) == 1 and top >= bar("words_min", 2):
        return best, "words", []
    return [], None, likely[:5]


PICKED = {"stamp": "the order's stamp names it", "named": "you named this seat", "slash": "the skill you typed",
          "jev": "Jev picked it from the request", "jev+words": "Jev and the words agree", "words": "the words of the request",
          "chat": "this chat chose it"}


def make_rec(sid, rows, lead, picked_by, transcript, prev, agent=None, candidates=None):
    M = load()
    lead = lead or (M["row"][rows[0]]["lead"] if rows else None)
    skills = list(dict.fromkeys(s for k in rows for s in M["row"][k].get("skills") or []))
    rec = {"lead": lead, "rows": rows, "picked_by": picked_by, "at": now_txt(), "cleared": False,
           "transcript": transcript or prev.get("transcript"), "agent": agent or prev.get("agent"),
           "seat_file": seat_file(lead) if lead else None,
           "skills": [s for s in skills if skill_installed(s)], "missing_skills": [s for s in skills if not skill_installed(s)],
           "judge": "cto-james" if lead == "chief-engineer-john" else "chief-engineer-john",
           "staff": JUNIORS.get(lead) or (HEADS if lead in ("cto-james", "chief-engineer-john", "exec-assistant-tim") else []),
           "row_unset": bool(lead and not rows), "candidates": candidates or []}
    rec["office_name"] = tag(sid, lead, rec["transcript"]) if lead else None
    return rec


def candidates_text(cands, sid, head):
    lines = [head]
    for k in cands:
        lines.append(f"- {row_text(k)}")
        lines.append(f'  run: {cmd()} set --row {num_of(k)} --session {sid} --why "few words"')
    lines.append(f"Only if none fits: run `{cmd()} rows`, then the same command with that row's number.")
    lines.append("Until a row is set, edits and helpers are " + ("refused." if guard_mode() == "enforce" else
                                                                "flagged (the guard is in advise mode)."))
    return "\n".join(lines)


HEAD_UNSURE = "Pick the one row below whose work this is (most likely first). Run its command once, before anything else:"
HEAD_SEAT = "The seat is set; the row is not. Pick the one row below whose work this is and run its command once:"


def block(rec, sid):
    lead = rec.get("lead")
    lines = [f"You lead this chat as {who(lead)} ({lead}; {PICKED.get(rec.get('picked_by'), 'picked by the router')})."]
    if rec.get("office_name"):
        lines.append(f"The Workspace office now shows this chat's seat as {lead} (callsign {rec['office_name']}).")
    if rec.get("row_unset"):
        cands = rec.get("candidates") or [r["id"] for r in load()["rows"] if r["lead"] == lead][:5]
        lines.append(candidates_text(cands, sid, HEAD_SEAT))
    else:
        lines.append("This chat's row: " + "; ".join(row_text(k) for k in rec.get("rows") or []) + ".")
    lines.append("The load list, before you edit anything or start a helper:")
    lines.append(f"- Read the seat file and work as it says: {rec.get('seat_file') or f'no agent file for {lead} was found'}")
    lines.append(f"- Load these skills (Skill tool, once each): {', '.join(rec.get('skills') or []) or 'none'}")
    if rec.get("missing_skills"):
        lines.append(f"- Named by the row but not installed here, so not required: {', '.join(rec['missing_skills'])}")
    lines.append(f"Judge: {who(rec['judge'])} ({rec['judge']}). Nobody grades their own work.")
    if rec.get("staff"):
        lines.append(f"Hand-off seats: {', '.join(rec['staff'])}.")
    lines.append(f"Guard: {guard_mode()}" + (" (edits and helpers are refused until the list is done)." if
                                             guard_mode() == "enforce" else " (it reminds you; it refuses nothing)."))
    lines.append(f'Wrong row or seat? {cmd()} set --row KNNN --session {sid} --why "few words"  (or `set <seat> --session {sid}`)')
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------------------- route
def route(d):
    if d.get("agent_id"):
        return 0                                        # a helper is never routed
    sid, prompt = sid_of(d), str(d.get("prompt") or "")
    if not sid or any(m in prompt for m in NOT_PERSON):
        return 0
    rec = load_rec(sid)
    if rec.get("_bad"):
        return 0
    transcript = d.get("transcript_path") if isinstance(d.get("transcript_path"), str) else None
    typed = REMINDER.sub(" ", prompt).strip()
    stamp = read_stamp(prompt)
    if rec.get("lead") and not stamp:
        named = named_seat(typed)
        if named and named != rec["lead"]:
            new = make_rec(sid, rec.get("rows") or [], named, "named", transcript, rec)
            save_rec(sid, new)
            log({"ev": "switch", "s": sid[:12], "from": rec["lead"], "to": named})
            emit("UserPromptSubmit", f"A new lead was named for this chat: {who(named)}.\n" + block(new, sid))
        return 0
    if rec and not stamp and SHORT_REPLY.fullmatch(typed):
        return 0
    if stamp:
        if stamp["bad"]:
            save_rec(sid, {"lead": None, "candidates": stamp["near"][:5], "at": now_txt(), "transcript": transcript})
            log({"ev": "stamp_bad", "s": sid[:12]})
            emit("UserPromptSubmit", candidates_text(stamp["near"][:5], sid, f"This request's stamp is refused: "
                                                     f"{stamp['bad']}. It is never guessed. Set the row it meant:"))
            return 0
        rows, lead, by, cands = stamp["rows"], stamp["seat"], "stamp", []
    else:
        jev = J.ask(typed, load()["rows"]) if J.on() else None
        rows, by, cands = decide(typed, jev, slashes(prompt))
        lead = named_seat(typed)
        if lead:
            by = "named"
        log({"ev": "jev", "s": sid[:12], "on": J.on(), "ok": jev is not None})
    if not (lead or rows):
        log({"ev": "route", "s": sid[:12], "lead": None, "candidates": [num_of(k) for k in cands]})
        if cands:
            save_rec(sid, {"lead": None, "candidates": cands, "at": now_txt(), "transcript": transcript,
                           "agent": d.get("agent_type")})
            emit("UserPromptSubmit", candidates_text(cands, sid, HEAD_UNSURE))
        return 0
    new = make_rec(sid, rows, lead, by, transcript, rec, d.get("agent_type"), cands)
    save_rec(sid, new)
    log({"ev": "route", "s": sid[:12], "lead": new["lead"], "rows": [num_of(k) for k in rows], "by": by})
    emit("UserPromptSubmit", block(new, sid))
    return 0


# --------------------------------------------------------------------------------------------------------- guard
def scan(transcript):
    """(files read since the last summary, skills loaded) from the chat's transcript."""
    reads, skills = set(), set()
    try:
        with open(transcript, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if any(b in line for b in BOUNDARY):
                    reads = set()
                for raw in READ_USE.findall(line):
                    try:
                        raw = json.loads(f'"{raw}"')
                    except Exception:
                        pass
                    reads.add(raw.replace("\\", "/").lower())
                skills |= {s.split(":")[-1] for s in SKILL_USE.findall(line) + SLASH_USE.findall(line)}
    except Exception:
        pass
    return reads, skills


def missing(rec, transcript):
    """What the load list still lacks, as lines to show."""
    if not rec.get("lead"):
        cands = rec.get("candidates") or []
        return ["This chat has no lead seat yet. " + (f"Set one of: {', '.join(f'{num_of(k)} {k}' for k in cands)} "
                f"with {cmd()} set --row KNNN --session <this chat> --why \"...\"" if cands
                else f"Run {cmd()} rows, then set --row KNNN --session <this chat> --why \"...\".")]
    if rec.get("row_unset"):
        return [f"{who(rec['lead'])} leads, but the row is not set. Run {cmd()} rows, then set --row KNNN."]
    reads, have = scan(transcript)
    out = []
    f = rec.get("seat_file")
    by_agent = rec.get("agent") and rec.get("agent") == rec.get("lead")     # started with --agent: already its prompt
    if f and os.path.isfile(f) and not by_agent and not any(r.endswith(f"/agents/{rec['lead']}.md") for r in reads):
        out.append(f"Read the seat file: {f}")
    left = [s for s in rec.get("skills") or [] if s not in have]
    if left:
        out.append(f"Load these skills (Skill tool, once each): {', '.join(left)}")
    return out


def guard(d):
    tool = d.get("tool_name")
    if tool not in EDIT_TOOLS + HELPER_TOOLS or d.get("agent_id"):
        return 0
    sid = sid_of(d)
    if not sid:
        return 0
    rec = load_rec(sid)
    if rec.get("_bad") or rec.get("cleared"):
        return 0
    transcript = d.get("transcript_path") or rec.get("transcript") or ""
    miss = missing(rec, transcript)
    if not miss:
        rec["cleared"] = True
        save_rec(sid, rec)
        log({"ev": "cleared", "s": sid[:12], "lead": rec.get("lead")})
        return 0
    text = "The load list for this chat is not done:\n" + "\n".join(f"{i}. {m}" for i, m in enumerate(miss, 1))
    if guard_mode() == "enforce":
        log({"ev": "refuse", "s": sid[:12], "lead": rec.get("lead"), "tool": tool, "n": len(miss)})
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": "Refused. " + text + "\nThen try again."}}))
        return 0
    if rec.get("advised") == text:
        return 0                                        # advise once for each state, never on every edit
    rec["advised"] = text
    save_rec(sid, rec)
    log({"ev": "advise", "s": sid[:12], "lead": rec.get("lead"), "tool": tool, "n": len(miss)})
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "additionalContext": "Advice from the Agent Org guard (advise mode: "
                                             "nothing is refused). " + text},
                      "systemMessage": "Agent Org guard (advise): the load list is not done."}))
    return 0


def stop(d):
    if guard_mode() != "enforce" or d.get("stop_hook_active") or d.get("agent_id"):
        return 0
    sid = sid_of(d)
    rec = load_rec(sid) if sid else {}
    if rec.get("_bad") or rec.get("cleared") or not rec.get("lead"):
        return 0
    key = f"{rec.get('lead')}|{rec.get('at')}"
    if rec.get("stop_blocked") == key:
        return 0
    miss = missing(rec, d.get("transcript_path") or rec.get("transcript") or "")
    if not miss:
        return 0
    rec["stop_blocked"] = key
    save_rec(sid, rec)
    print(json.dumps({"decision": "block", "reason": "Before this reply ends, the load list is not done:\n"
                      + "\n".join(miss) + "\nDo these now. This check holds a reply once."}))
    return 0


def resumed(d):
    if d.get("agent_id"):
        return 0
    sid = sid_of(d)
    rec = load_rec(sid) if sid else {}
    if rec.get("_bad") or not rec.get("lead"):
        return 0
    if d.get("source") != "resume":
        rec.update(cleared=False, stop_blocked=None, advised=None)
    save_rec(sid, rec)
    emit("SessionStart", ("This chat was summarised, so the files you read are gone: read them again.\n"
                          if d.get("source") != "resume" else "This chat was resumed.\n") + block(rec, sid))
    return 0


# ------------------------------------------------------------------------------------------------- the commands
def set_cmd(argv):
    args, pos, i = {}, [], 0
    while i < len(argv):
        if argv[i] in ("--row", "--session", "--why") and i + 1 < len(argv):
            args[argv[i]] = argv[i + 1]
            i += 2
        else:
            pos.append(argv[i])
            i += 1
    sid = args.get("--session", "")
    if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", sid) or not (pos or args.get("--row")):
        print('Usage: set [<seat>] [--row <row>] --session <id> --why "<reason>"', file=sys.stderr)
        return 2
    rec = load_rec(sid)
    if rec.get("_bad"):
        print("This chat's record cannot be read; nothing changed.", file=sys.stderr)
        return 2
    seat = seat_key(pos[0]) if pos else None
    if pos and not seat:
        print(f"No seat {pos[0]}. Seats: {', '.join(sorted(seats()))}.", file=sys.stderr)
        return 2
    rows = rec.get("rows") or []
    if args.get("--row"):
        k = row_key(args["--row"])
        if not k:
            print(f"No row {args['--row']} (nearest: {', '.join(near_rows(args['--row']))}). `rows` lists them.",
                  file=sys.stderr)
            return 2
        rows = [k]
        seat = seat or (rec.get("lead") if rec.get("row_unset") else None) or load()["row"][k]["lead"]
    new = make_rec(sid, rows, seat, "chat", None, rec, candidates=rec.get("candidates"))
    new["why"] = str(args.get("--why") or "")[:200]
    save_rec(sid, new)
    log({"ev": "set", "s": sid[:12], "from": [rec.get("lead")] + [num_of(k) for k in rec.get("rows") or []],
         "to": [new["lead"]] + [num_of(k) for k in rows], "why": new["why"]})
    out = sys.stdout
    out.flush()
    out.buffer.write((block(new, sid) + "\n").encode("utf-8"))
    out.buffer.flush()
    return 0


def rows_cmd(argv):
    fam = argv[argv.index("--family") + 1] if "--family" in argv and argv.index("--family") + 1 < len(argv) else None
    M = load()
    if fam and fam not in M["families"]:
        print(f"No family {fam}. Families: {', '.join(M['families'])}.")
        return 1
    lines = []
    for f in [fam] if fam else M["families"]:
        lines.append(f"{f}:")
        lines += [f"  {r['num']} {r['id']} (lead {r['lead']}): {r['says']}" for r in M["rows"] if r["family"] == f]
    lines.append('Set one: set --row <number or name> --session <id> --why "<reason>". '
                 "Stamp an order: stamp <row> [--seat <seat>] [--second <row>].")
    sys.stdout.flush()
    sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


def stamp_cmd(argv):
    args, pos, i = {}, [], 0
    while i < len(argv):
        if argv[i] in ("--seat", "--second") and i + 1 < len(argv):
            args[argv[i]] = argv[i + 1]
            i += 2
        else:
            pos.append(argv[i])
            i += 1
    if not pos:
        print("Usage: stamp <row> [--seat <seat>] [--second <row>]", file=sys.stderr)
        return 2
    try:
        line = stamp_line(pos[0], args.get("--seat"), args.get("--second"))
    except ValueError as e:
        print(f"stamp: {e}", file=sys.stderr)
        return 2
    sys.stdout.flush()
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))   # one line, UTF-8 whatever the console's code page
    sys.stdout.buffer.flush()
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode in ("set", "rows", "stamp", "selftest"):
        if mode == "selftest":
            import router_selftest
            return router_selftest.main(sys.modules[__name__], sys.argv[2:])
        return {"set": set_cmd, "rows": rows_cmd, "stamp": stamp_cmd}[mode](sys.argv[2:])
    try:
        d = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        if not isinstance(d, dict):
            return 0
        return {"route": route, "guard": guard, "stop": stop, "resumed": resumed}.get(mode, lambda _d: 0)(d) or 0
    except Exception:
        return 0


if __name__ == "__main__":
    sys.exit(main())
