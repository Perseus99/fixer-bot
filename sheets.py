"""Read-only access to players' campaign character sheets (Google Sheets).

Needs a Google service account key at GOOGLE_KEY_FILE (default: google-key.json).
Players share their sheet with the service account email (Viewer is enough).
Links are stored in links.json: {discord_user_id: spreadsheet_id}.
"""
import asyncio
import json
import os
import re

import gspread

KEY_FILE = os.environ.get("GOOGLE_KEY_FILE", "google-key.json")
LINKS_FILE = os.environ.get("LINKS_FILE", "links.json")

_gc = None


def client():
    global _gc
    if _gc is None:
        _gc = gspread.service_account(filename=KEY_FILE, scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    return _gc


def service_email() -> str:
    with open(KEY_FILE) as f:
        return json.load(f)["client_email"]


# ---------- links ----------
def _load() -> dict:
    try:
        with open(LINKS_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def get_link(user_id: int):
    return _load().get(str(user_id))


def set_link(user_id: int, sheet_id: str):
    data = _load()
    data[str(user_id)] = sheet_id
    with open(LINKS_FILE, "w") as f:
        json.dump(data, f, indent=1)


def sheet_id_from(url_or_id: str):
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", url_or_id)
    if m:
        return m.group(1)
    return url_or_id if re.fullmatch(r"[a-zA-Z0-9_-]{20,}", url_or_id) else None


# ---------- reading ----------
RANGES = [
    "Chargen!C2:C3",            # 0: Name, Handle
    "Chargen!I2:L2",            # 1: Role (I2) ... Rank (L2)
    "'Role Abilities'!C31:K31",  # 2: 2nd Role (C) ... Rank (K)
    "'Role Abilities'!C59:K59",  # 3: 3rd Role (C) ... Rank (K)
    "Skills!B3:P62",            # 4: skills, two blocks (B..H and J..P)
    "Stats!D27:F34",            # 5: weapons: name, To Hit, Damage
    "Stats!F15:F17",            # 6: current HP (F15), "out of N" max HP (F17)
    "Stats!K15",                # 7: Initiative bonus (REF + mods)
    "Stats!O16:O18",            # 8: head SP (O16), body SP (O18)
    "Stats!K21:L21",            # 9: Death Save (BODY), base penalty
    "Stats!U4",                 # 10: REF now (for dodging: REF 8+ can dodge ranged attacks)
    "'Role Abilities'!N6:O12",   # 11-13: point abilities (Tech/Medtech/Solo), name N, points O
    "'Role Abilities'!N34:O40",
    "'Role Abilities'!N62:O68",
]


def _num(v):
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None


def _cell(rows, r, c):
    try:
        return rows[r][c]
    except IndexError:
        return ""


def norm(name: str) -> str:
    return re.sub(r"\s*\(x2\)\s*$", "", str(name)).strip().lower()


def _read(sheet_id: str) -> dict:
    ss = client().open_by_key(sheet_id)
    res = ss.values_batch_get(RANGES, params={"valueRenderOption": "UNFORMATTED_VALUE"})
    vr = [v.get("values", []) for v in res["valueRanges"]]

    name = _cell(vr[0], 1, 0) or _cell(vr[0], 0, 0) or "Unnamed"
    roles = []
    for rows, rcol, kcol in ((vr[1], 0, 3), (vr[2], 0, 8), (vr[3], 0, 8)):
        role = str(_cell(rows, 0, rcol)).strip()
        if role:
            roles.append((role, _num(_cell(rows, 0, kcol)) or 0))

    skills = {}
    for row in vr[4]:
        for off in (0, 8):
            nm = _cell([row], 0, off)
            base = _num(_cell([row], 0, off + 6))
            if nm and base is not None and str(_cell([row], 0, off + 2)) != "LVL":
                skills[norm(nm)] = (str(nm).strip(), base)

    weapons = []
    for row in vr[5]:
        wn, hit, dmg = (row + ["", "", ""])[:3]
        if wn and str(wn) != "None":
            weapons.append((str(wn), _num(hit) or 0, str(dmg)))
    m = re.search(r"(\d+)", str(_cell(vr[6], 2, 0)))
    max_hp = int(m.group(1)) if m else None
    cur_hp = _num(_cell(vr[6], 0, 0))
    combat = {
        "init": _num(_cell(vr[7], 0, 0)),
        "ref": _num(_cell(vr[10], 0, 0)) if len(vr) > 10 else None,
        "max_hp": max_hp,
        "hp": cur_hp if cur_hp is not None else max_hp,
        "sp_head": _num(_cell(vr[8], 0, 0)) or 0,
        "sp_body": _num(_cell(vr[8], 2, 0)) or 0,
        "body": _num(_cell(vr[9], 0, 0)),
        "penalty": _num(str(_cell(vr[9], 0, 1)).replace("+", "")) or 0,
    }
    points = {}
    for rows in vr[11:14]:
        for row in rows:
            nm, pts = (list(row) + ["", ""])[:2]
            if str(nm).strip() and _num(pts):
                points[str(nm).strip().lower()] = points.get(str(nm).strip().lower(), 0) + _num(pts)
    return {"id": sheet_id, "name": name, "roles": roles, "skills": skills, "weapons": weapons,
            "combat": combat, "points": points}


async def read(sheet_id: str) -> dict:
    """Read a character (runs in a thread so the bot doesn't freeze)."""
    return await asyncio.to_thread(_read, sheet_id)


def find(options, query: str):
    """Case-insensitive match: exact first, then prefix, then contains."""
    q = query.strip().lower()
    for pred in (lambda k: k == q, lambda k: k.startswith(q), lambda k: q in k):
        hits = [k for k in options if pred(k.lower())]
        if hits:
            return hits[0]
    return None
