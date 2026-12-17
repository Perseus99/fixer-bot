"""Combat tracker rules. CPR Core: Initiative p.126, damage & armor p.186,
wound states & Death Saves p.187-188, Autofire p.173. Pure logic, no Discord."""
import copy
import json
import math
import os
import random

import dice

FIGHTS_FILE = os.environ.get("FIGHTS_FILE", "fights.json")
d = dice.d


# ---------- storage ----------
def load_all() -> dict:
    try:
        with open(FIGHTS_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_all(data: dict):
    tmp = FIGHTS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, FIGHTS_FILE)


def new_fight() -> dict:
    return {"combatants": [], "turn": -1, "round": 0, "msg_id": None, "history": [], "log": []}


def snapshot(fight: dict):
    """Save state for /init undo (keeps last 20)."""
    snap = {k: copy.deepcopy(fight[k]) for k in ("combatants", "turn", "round")}
    fight["history"] = (fight["history"] + [snap])[-20:]


def undo(fight: dict) -> bool:
    if not fight["history"]:
        return False
    snap = fight["history"].pop()
    fight.update(snap)
    return True


# ---------- combatants ----------
def make(name, ref, hp, sp_head, sp_body, body, uid=None, npc=False, base_penalty=0, init_roll=None):
    roll = init_roll if init_roll is not None else d(10)  # Initiative never explodes (table ruling: not a Skill Check)
    return {
        "name": name, "uid": uid, "npc": npc, "ref": ref, "roll": roll, "init": ref + roll, "tb": [],
        "hp": hp, "max_hp": hp, "sp_head": sp_head, "sp_body": sp_body, "body": body,
        "base_penalty": base_penalty, "penalty": base_penalty, "crits": [], "dead": False,
    }


def find(fight: dict, name: str):
    q = name.strip().lower()
    for c in fight["combatants"]:
        if c["name"].lower() == q:
            return c
    hits = [c for c in fight["combatants"] if c["name"].lower().startswith(q)]
    return hits[0] if len(hits) == 1 else None


def has_crit(c: dict, name: str) -> bool:
    return any(x.strip().lower() == name.lower() for x in c.get("crits", []))


def can_dodge(c: dict) -> bool:
    """REF 8+ can dodge Ranged Attacks with Evasion (Core p.172).
    Dismembered Leg: cannot dodge (Core p.187). GM override c["dodge"] covers the
    Reflex Co-Processor etc. (Black Chrome; Interface RED 2 and 5)."""
    if has_crit(c, "Dismembered Leg"):
        return False
    if c.get("dodge") is not None:
        return c["dodge"]
    return (c.get("ref_stat") if c.get("ref_stat") is not None else c["ref"]) >= 8


def unique_name(fight: dict, name: str) -> str:
    names = {c["name"].lower() for c in fight["combatants"]}
    if name.lower() not in names:
        return name
    n = 2
    while f"{name} {n}".lower() in names:
        n += 1
    return f"{name} {n}"


def unit_key(c: dict):
    """Grouped NPCs share one Initiative slot (table option); everyone else is their own unit."""
    return ("g", c["group"]) if c.get("group") else ("c", id(c))


def same_unit(a: dict | None, b: dict | None) -> bool:
    return a is not None and b is not None and unit_key(a) == unit_key(b)


def group_members(fight: dict, group: str) -> list:
    return [c for c in fight["combatants"] if c.get("group") == group]


def unique_group(fight: dict, name: str) -> str:
    used = {c.get("group", "").lower() for c in fight["combatants"] if c.get("group")}
    if name.lower() not in used:
        return name
    for letter in "BCDEFGHIJKLMNOPQRSTUVWXYZ":  # 2nd squad of the same name: "Snake Nomad B"
        if f"{name} {letter}".lower() not in used:
            return f"{name} {letter}"
    return f"{name} {len(used) + 1}"


def add(fight: dict, c: dict):
    """Add to the Initiative Queue. Ties roll again (Core p.126)."""
    current = fight["combatants"][fight["turn"]] if 0 <= fight["turn"] < len(fight["combatants"]) else None
    if c.get("group"):
        mates = group_members(fight, c["group"])
        if mates:  # join the group's slot exactly (same Initiative + tie-breaks)
            c["init"], c["tb"] = mates[0]["init"], list(mates[0]["tb"])
    fight["combatants"].append(c)
    resort(fight)
    if current:
        fight["turn"] = fight["combatants"].index(current)


def resort(fight: dict):
    cs = fight["combatants"]
    units = {}
    for c in cs:
        units.setdefault(unit_key(c), []).append(c)
    while True:
        slots = {}
        for u in units.values():
            slots.setdefault((u[0]["init"], tuple(u[0]["tb"])), []).append(u)
        tied = [g for g in slots.values() if len(g) > 1]
        if not tied:
            break
        for g in tied:
            for u in g:
                r = d(10)
                for c in u:
                    c["tb"].append(r)
    order = sorted(units.values(), key=lambda u: (u[0]["init"], u[0]["tb"]), reverse=True)
    cs[:] = [c for u in order for c in u]


def remove(fight: dict, c: dict):
    cs = fight["combatants"]
    idx = cs.index(c)
    cs.remove(c)
    if idx < fight["turn"] or (idx == fight["turn"] and fight["turn"] >= len(cs)):
        fight["turn"] -= 1
    if not cs:
        fight["turn"] = -1


# ---------- wounds ----------
def wound(c: dict):
    """(state, effect) per Core p.187."""
    if c["dead"]:
        return "Dead", ""
    if c["hp"] < 1:
        return "Mortally Wounded", "-4 all Actions, -6 MOVE, Death Save each Turn"
    if c["hp"] < math.ceil(c["max_hp"] / 2):
        return "Seriously Wounded", "-2 all Actions"
    if c["hp"] < c["max_hp"]:
        return "Lightly Wounded", ""
    return "Unhurt", ""


def add_crit(c: dict, crit: dict):
    """Record a Critical Injury; some raise the Base Death Save Penalty by 1."""
    c["crits"].append(crit["name"])
    if "Death Save Penalty is increased by 1" in crit["effect"]:
        c["base_penalty"] += 1
        c["penalty"] += 1


def apply_hit(c: dict, dmg: int, location: str = "body", half_armor: bool = False,
              crit: dict | None = None, attack: bool = True) -> dict:
    """Core p.186: subtract SP, rest to HP; any damage through ablates SP by 1.
    Head (Aimed Shot): damage through x2 (x3 with Cracked Skull, Core p.188). Melee/Martial Arts ignore half SP (round up).
    Critical Injury: +5 Bonus Damage straight to HP (doesn't ablate).
    Mortally Wounded targets hit by an Attack suffer a Critical Injury and +1 Death Save Penalty."""
    key = "sp_head" if location == "head" else "sp_body"
    sp = c[key]
    eff = sp - math.ceil(sp / 2) if half_armor else sp
    through = max(0, dmg - eff)
    if location == "head":
        through *= 3 if has_crit(c, "Cracked Skull") else 2
    was_mortal = c["hp"] < 1
    c["hp"] -= through
    ablated = through > 0 and sp > 0
    if ablated:
        c[key] = sp - 1
    extra_crit = None
    if attack and was_mortal and not crit:
        extra_crit = dice.crit(location)
        crit = extra_crit
    if crit:
        add_crit(c, crit)
        c["hp"] -= 5
    if attack and was_mortal:
        c["penalty"] += 1
    return {"sp_used": eff, "through": through, "ablated": ablated, "crit": crit,
            "forced_crit": extra_crit is not None, "hp": c["hp"]}


def heal(c: dict, amount: int):
    was_mortal = c["hp"] < 1
    c["hp"] = min(c["max_hp"], c["hp"] + amount)
    if was_mortal and c["hp"] >= 1:
        c["penalty"] = c["base_penalty"]  # Stabilized: penalty resets (Core p.188)


def death_save(c: dict) -> dict:
    """Core p.188: roll 1d10 + Death Save Penalty; must be under BODY. A natural 10 always fails.
    Every Death Save raises the penalty by 1."""
    roll = d(10)
    total = roll + c["penalty"]
    ok = roll != 10 and total < c["body"]
    c["penalty"] += 1
    if not ok:
        c["dead"] = True
    return {"roll": roll, "penalty": total - roll, "total": total, "body": c["body"], "ok": ok}


def autofire(total: int, dv: int, cap: int) -> dict:
    """Core p.173: if you beat the DV, roll 2d6 x (amount you beat it by), max = cap.
    Both dice 6 = Critical Injury."""
    beat = total - dv
    if beat <= 0:
        return {"hit": False}
    mult = min(beat, cap)
    a, b = d(6), d(6)
    return {"hit": True, "dice": [a, b], "mult": mult, "damage": (a + b) * mult, "crit": a == 6 and b == 6}


# ---------- turns ----------
def next_turn(fight: dict):
    """Advance to the next living unit. A group gets one turn (its first living member holds the marker)."""
    cs = fight["combatants"]
    if not cs:
        return None
    prev = cs[fight["turn"]] if 0 <= fight["turn"] < len(cs) else None
    wrapped = False
    for _ in range(len(cs) + 1):
        fight["turn"] += 1
        if fight["turn"] >= len(cs):
            fight["turn"] = 0
            fight["round"] += 1
            wrapped = True
        if fight["round"] == 0:
            fight["round"] = 1
        c = cs[fight["turn"]]
        if c["dead"] or (not wrapped and same_unit(c, prev)):
            continue
        return c
    return None
