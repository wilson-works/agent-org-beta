"""Optional: ask Jev, TypeSafe's System One model, which row a request is (Agent Org router, BETA).

Jev is on only while TYPESAFE_API_KEY is set in the environment the hook runs in (a user setting; see the README).
With no key nothing is sent anywhere and the router routes by the words. When the key is set, what leaves this computer
is the first 600 characters of the request and the row table's descriptions, sent to the endpoint below over HTTPS.
ask() returns None for every failure (no key, timeout, bad status, bad body), so the caller falls back to the words.
"""
import json
import os
import urllib.request

ENDPOINT = os.environ.get("JEV_ENDPOINT") or "https://api.typesafe.ai/v1/systemone"
MODEL = os.environ.get("JEV_MODEL") or "jev-1.13.0"
TIMEOUT_S = 2.0
INSTRUCTIONS = ("A person typed request_text to their AI software team. Which kind of work is it? The answer decides "
                "which seat leads the chat and which skills it loads. Judge the work asked for, not the topics "
                "mentioned. If it fits nothing, answer none.")


def key():
    k = str(os.environ.get("TYPESAFE_API_KEY") or "").strip()
    return k or None


def on():
    return key() is not None


def questions(rows):
    crit = {}
    for r in rows:
        c = r["says"][0].upper() + r["says"][1:] + "."
        if r.get("not_for"):
            c += " Not: " + r["not_for"] + "."
        crit[r["id"]] = c
    crit["none"] = "None of these fits, or it is a short reply with no task in it (yes, ok, thanks, go on)."
    return {"kind": {"type": "choice", "instructions": INSTRUCTIONS, "criteria": crit}}


def ask(text, rows, timeout_s=TIMEOUT_S):
    """Jev's answers map ({"kind": {"choice", "confidence", "probabilities"}}), or None."""
    k = key()
    if not k or not str(text or "").strip():
        return None
    body = {"model": MODEL, "state": {"request_text": str(text)[:600]}, "questions": questions(rows)}
    req = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Authorization": "Bearer " + k, "Content-Type": "application/json",
                                          "User-Agent": "agent-org-router-beta/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            got = json.loads(resp.read().decode("utf-8"))
        answers = got.get("answers") if isinstance(got, dict) else None
        return answers if isinstance(answers, dict) and isinstance(answers.get("kind"), dict) else None
    except Exception:
        return None
