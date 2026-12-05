"""Cyberpunk RED dice logic. Rules verified against CPR Core and Interface RED Vol. 2."""
import random
import re

d = lambda sides: random.randint(1, sides)


def skill_roll(base: int):
    """STAT + Skill (+mods) + 1d10. Core p.130: natural 10 adds another d10,
    natural 1 subtracts another d10. The extra die never chains."""
    first = d(10)
    extra = 0
    note = ""
    if first == 10:
        extra = d(10)
        note = f"Critical Success! +{extra}"
    elif first == 1:
        extra = -d(10)
        note = f"Critical Failure! {extra}"
    return {"die": first, "extra": extra, "total": base + first + extra, "note": note}


def damage_roll(count: int, bonus: int = 0):
    """Xd6 damage. Core p.187: two or more 6s = Critical Injury (+5 bonus damage)."""
    dice = [d(6) for _ in range(count)]
    crit = dice.count(6) >= 2
    return {"dice": dice, "total": sum(dice) + bonus, "crit": crit}


EXPR = re.compile(r"^\s*(\d*)d(\d+)\s*([+-]\s*\d+)?\s*$", re.I)


def generic_roll(expr: str):
    """Plain NdX+M roll, no special rules."""
    m = EXPR.match(expr)
    if not m:
        return None
    n = int(m.group(1) or 1)
    sides = int(m.group(2))
    mod = int(m.group(3).replace(" ", "")) if m.group(3) else 0
    if not (1 <= n <= 100 and 2 <= sides <= 1000):
        return None
    dice = [d(sides) for _ in range(n)]
    return {"dice": dice, "mod": mod, "total": sum(dice) + mod}


# Interface RED Vol. 2, "Night City Weather", pp.16-17. Values as printed.
SEASONS = {
    "dec-feb": [
        ("Cold (Around 35°F/2°C)", "Clear"),
        ("Cold (Around 40°F/4°C)", "Light Rain/Sleet"),
        ("Cold (Around 40°F/4°C)", "Overcast"),
        ("Cool (Around 50°F/10°C)", "Overcast"),
        ("Cool (Around 50°F/10°C)", "Heavy Rain/Sleet"),
        ("Cool (Around 60°F/15°C)", "Strange"),
    ],
    "mar-may": [
        ("Cold (Around 40°F/4°C)", "Clear"),
        ("Cool (Around 50°F/10°C)", "Light Rain"),
        ("Cool (Around 50°F/10°C)", "Overcast"),
        ("Cool (Around 50°F/10°C)", "Light Rain"),
        ("Warm (Around 60°F/15°C)", "Heavy Rain"),
        ("Warm (Around 70°F/21°C)", "Strange"),
    ],
    "jun-aug": [
        ("Warm (Around 60°F/15°C)", "Light Rain"),
        ("Warm (Around 70°F/21°C)", "Clear"),
        ("Warm (Around 70°F/21°C)", "Overcast"),
        ("Hot (Around 80°F/27°C)", "Overcast"),
        ("Hot (Around 80°F/27°C)", "Clear"),
        ("Hot (Around 90°F/32°C)", "Strange"),
    ],
    "sep-nov": [
        ("Cool (Around 40°F/4°C)", "Light Rain/Sleet"),
        ("Warm (Around 60°F/15°C)", "Clear"),
        ("Warm (Around 60°F/15°C)", "Overcast"),
        ("Warm (Around 60°F/15°C)", "Overcast"),
        ("Warm (Around 70°F/21°C)", "Clear"),
        ("Hot (Around 80°F/27°C)", "Strange"),
    ],
}

# (condition, duration dice: ("min", n) = 1d6 x 10 minutes, ("hr", 1) = 1d6 hours, ("day", 1) = 1d6 days)
STRANGE = [
    ("Radioactive Windstorm", "min"),
    ("Ash Storm", "min"),
    ("Flooding", "day"),
    ("Blood Rain", "hr"),
    ("Acid Rain", "hr"),
    ("Deadly Thunderstorm", "min"),
    ("Inversion Smog", "day"),
    ("COLD_OR_HEAT", "day"),
    ("Dust Storm", "min"),
    ("Blackout", "day"),
]


def _duration(kind: str):
    r = d(6)
    if kind == "min":
        return f"{r * 10} minutes"
    if kind == "hr":
        return f"{r} hour{'s' if r > 1 else ''}"
    return f"{r} day{'s' if r > 1 else ''}"


def weather_roll(season: str):
    """Roll 1d6 for Temperature and 1d6 for Current Conditions. On a 6 for
    Conditions, roll 1d10 for Strange Condition and a separate 1d10 for duration."""
    table = SEASONS[season]
    t_roll, c_roll = d(6), d(6)
    temp = table[t_roll - 1][0]
    cond = table[c_roll - 1][1]
    out = {"temp": temp, "temp_roll": t_roll, "cond": cond, "cond_roll": c_roll, "strange": None}
    if cond == "Strange":
        s_roll, dur_roll = d(10), d(10)
        name = STRANGE[s_roll - 1][0]
        if name == "COLD_OR_HEAT":
            name = "Cold Snap" if temp.startswith(("Cold", "Cool")) else "Heat Wave"
        out["strange"] = {
            "cond": name,
            "cond_roll": s_roll,
            "duration": _duration(STRANGE[dur_roll - 1][1]),
            "dur_roll": dur_roll,
        }
    return out
