"""LUCK tracker (GM tool): pools, spends and a per-session log, saved to luck.json.

LUCK Pool refills at the beginning of each session (Core p.70).
Modes follow a table house rule: +2 per point spent BEFORE a roll, or 1 point AFTER a roll to reroll.
"""
import json
import os
import time

LUCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "luck.json")
MAX_PLAYERS = 5
MODES = {"before": "+2 before roll", "reroll": "reroll after"}


# ---------- storage ----------
def load_all() -> dict:
    try:
        with open(LUCK_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_all(data: dict):
    tmp = LUCK_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, LUCK_FILE)


# ---------- pools ----------
def new_tracker() -> dict:
    return {"players": [], "session": 1, "log": [], "msg_id": None}


def find(t: dict, name: str):
    name = name.strip().lower()
    return next((p for p in t["players"] if p["name"].lower() == name), None)


def add(t: dict, name: str, mx: int) -> str:
    """Add a player, or change an existing player's max. Returns a short result text."""
    name = name.strip()
    p = find(t, name)
    if p:
        p["max"] = mx
        p["cur"] = min(p["cur"], mx)
        return f"**{p['name']}** max LUCK set to {mx} (now {p['cur']}/{mx})."
    if len(t["players"]) >= MAX_PLAYERS:
        return f"The tracker is full ({MAX_PLAYERS} players). `/luck remove` someone first."
    t["players"].append({"name": name, "max": mx, "cur": mx})
    return f"**{name}** added with {mx}/{mx} LUCK."


def remove(t: dict, name: str) -> bool:
    p = find(t, name)
    if p:
        t["players"].remove(p)
    return bool(p)


def spend(t: dict, name: str, pts: int, mode: str, why: str):
    """Returns (ok, message)."""
    p = find(t, name)
    if not p:
        return False, "That player isn't on the tracker anymore."
    if pts < 1:
        return False, "Spend at least 1 point."
    if pts > p["cur"]:
        return False, f"**{p['name']}** only has {p['cur']} LUCK left."
    p["cur"] -= pts
    t["log"].append({"s": t["session"], "name": p["name"], "pts": pts, "mode": mode,
                     "why": why.strip() or "-", "t": int(time.time())})
    return True, f"**{p['name']}** spent {pts} LUCK ({MODES.get(mode, mode)}): {why.strip() or '-'}"


def undo(t: dict):
    """Undo the last spend of the current session. Returns the entry or None."""
    if not t["log"] or t["log"][-1]["s"] != t["session"]:
        return None
    e = t["log"].pop()
    p = find(t, e["name"])
    if p:
        p["cur"] = min(p["max"], p["cur"] + e["pts"])
    return e


def new_session(t: dict):
    t["session"] += 1
    for p in t["players"]:
        p["cur"] = p["max"]


# ---------- text ----------
def bar(cur: int, mx: int) -> str:
    return "▰" * cur + "▱" * max(0, mx - cur)


def line(e: dict) -> str:
    why = e["why"] if len(e["why"]) <= 120 else e["why"][:117] + "..."
    return f"S{e['s']} · **{e['name']}** −{e['pts']} ({MODES.get(e['mode'], e['mode'])}): {why}"


def recent(t: dict, n: int = 5) -> list:
    return [e for e in t["log"] if e["s"] == t["session"]][-n:]


def full_log(t: dict, name: str | None = None, session: int | None = None) -> str:
    rows = [e for e in t["log"]
            if (not name or e["name"].lower() == name.strip().lower()) and (not session or e["s"] == session)]
    if not rows:
        return ""
    out, cur = [], None
    for e in rows:
        if e["s"] != cur:
            cur = e["s"]
            out.append(f"\n— Session {cur} —")
        ts = time.strftime("%Y-%m-%d", time.gmtime(e["t"]))
        out.append(f"{ts}  {e['name']}  -{e['pts']}  ({MODES.get(e['mode'], e['mode'])})  {e['why']}")
    return "\n".join(out).strip()
