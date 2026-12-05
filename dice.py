"""Cyberpunk RED dice logic. Rules verified against CPR Core and Interface RED Vol. 2."""
import random
import re

d = lambda sides: random.randint(1, sides)

TERM = re.compile(r"([+-])?\s*(?:(\d*)d(\d+)|(\d+))", re.I)


def parse(expr: str):
    """Parse '1d10+14', '3d6', '2d6+1d4-2'. Returns list of (sign, count, sides) / (sign, 0, flat)."""
    s = expr.replace(" ", "").lower()
    if not s:
        return None
    pos, terms = 0, []
    for m in TERM.finditer(s):
        if m.start() != pos:
            return None
        pos = m.end()
        sign = -1 if m.group(1) == "-" else 1
        if m.group(3):
            n, sides = int(m.group(2) or 1), int(m.group(3))
            if not (1 <= n <= 50 and 2 <= sides <= 1000):
                return None
            terms.append((sign, n, sides))
        else:
            terms.append((sign, 0, int(m.group(4))))
    if pos != len(s) or not terms:
        return None
    return terms


def roll(expr: str):
    """Roll an expression. A lone 1d10 term follows Core p.130: natural 10 adds
    another d10, natural 1 subtracts another d10; the extra die never chains."""
    terms = parse(expr)
    if terms is None:
        return None
    total, parts, explode = 0, [], None
    for sign, n, sides in terms:
        if n == 0:
            total += sign * sides
            parts.append(f"{'-' if sign < 0 else '+'} {sides}")
            continue
        dice = [d(sides) for _ in range(n)]
        sub = sum(dice)
        extra_txt = ""
        if n == 1 and sides == 10 and dice[0] in (1, 10) and explode is None:
            extra = d(10)
            if dice[0] == 10:
                sub += extra
                explode = f"+{extra}"
                extra_txt = f" + 1d10 [{extra}]"
            else:
                sub -= extra
                explode = f"−{extra}"
                extra_txt = f" − 1d10 [{extra}]"
        total += sign * sub
        part = f"{'-' if sign < 0 else '+'} {n}d{sides} [{', '.join(map(str, dice))}]"
        part += extra_txt
        parts.append(part)
    text = " ".join(parts)
    text = text[2:] if text.startswith("+ ") else text
    return {"total": total, "text": text, "explode": explode}


def damage(expr: str):
    """Roll damage. Core p.187: two or more 6s on damage dice = Critical Injury."""
    terms = parse(expr)
    if terms is None:
        return None
    total, sixes, parts = 0, 0, []
    for sign, n, sides in terms:
        if n == 0:
            total += sign * sides
            parts.append(f"{'-' if sign < 0 else '+'} {sides}")
            continue
        dice = [d(sides) for _ in range(n)]
        if sides == 6:
            sixes += dice.count(6)
        total += sign * sum(dice)
        parts.append(f"{'-' if sign < 0 else '+'} {n}d{sides} [{', '.join(map(str, dice))}]")
    text = " ".join(parts)
    text = text[2:] if text.startswith("+ ") else text
    return {"total": total, "text": text, "crit": sixes >= 2}


# CPR Core p.187-188. (Injury, Effect, Quick Fix, Treatment)
CRIT_BODY = {
    2: ("Dismembered Arm", "The Dismembered Arm is gone. You drop any items in that dismembered arm's hand immediately. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
    3: ("Dismembered Hand", "The Dismembered Hand is gone. You drop any items in the dismembered hand immediately. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
    4: ("Collapsed Lung", "-2 to MOVE (minimum 1). Base Death Save Penalty is increased by 1.", "Paramedic DV15", "Surgery DV15"),
    5: ("Broken Ribs", "At the end of every Turn where you move further than 4m/yds on foot, you re-suffer this Critical Injury's Bonus Damage directly to your Hit Points.", "Paramedic DV13", "Paramedic DV15 or Surgery DV13"),
    6: ("Broken Arm", "The Broken Arm cannot be used. You drop any items in that arm's hand immediately.", "Paramedic DV13", "Paramedic DV15 or Surgery DV13"),
    7: ("Foreign Object", "At the end of every Turn where you move further than 4m/yds on foot, you re-suffer this Critical Injury's Bonus Damage directly to your Hit Points.", "First Aid or Paramedic DV13", "Quick Fix removes Injury Effect permanently"),
    8: ("Broken Leg", "-4 to MOVE (minimum 1)", "Paramedic DV13", "Paramedic DV15 or Surgery DV13"),
    9: ("Torn Muscle", "-2 to Melee Attacks", "First Aid or Paramedic DV13", "Quick Fix removes Injury Effect permanently"),
    10: ("Spinal Injury", "Next Turn, you cannot take an Action, but you can still take a Move Action. Base Death Save Penalty is increased by 1.", "Paramedic DV15", "Surgery DV15"),
    11: ("Crushed Fingers", "-4 to all Actions involving that hand", "Paramedic DV13", "Surgery DV15"),
    12: ("Dismembered Leg", "The Dismembered Leg is gone. -6 to MOVE (minimum 1). You cannot dodge attacks. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
}
CRIT_HEAD = {
    2: ("Lost Eye", "The Lost Eye is gone. -4 to Ranged Attacks & Perception Checks involving vision. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
    3: ("Brain Injury", "-2 to all Actions. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
    4: ("Damaged Eye", "-2 to Ranged Attacks & Perception Checks involving vision.", "Paramedic DV15", "Surgery DV13"),
    5: ("Concussion", "-2 to all Actions", "First Aid or Paramedic DV13", "Quick Fix removes Injury Effect permanently"),
    6: ("Broken Jaw", "-4 to all Actions involving speech", "Paramedic DV13", "Paramedic or Surgery DV13"),
    7: ("Foreign Object", "At the end of every Turn where you move further than 4m/yds on foot, you re-suffer this Critical Injury's Bonus Damage directly to your Hit Points.", "First Aid or Paramedic DV13", "Quick Fix removes Injury Effect permanently"),
    8: ("Whiplash", "Base Death Save Penalty is increased by 1.", "Paramedic DV13", "Paramedic or Surgery DV13"),
    9: ("Cracked Skull", "Aimed Shots to your head multiply the damage that gets through your SP by 3 instead of 2. Base Death Save Penalty is increased by 1.", "Paramedic DV15", "Paramedic or Surgery DV15"),
    10: ("Damaged Ear", "Whenever you move further than 4m/yds on foot in a Turn, you cannot take a Move Action on your next Turn. Additionally you take a -2 to Perception Checks involving hearing.", "Paramedic DV13", "Surgery DV13"),
    11: ("Crushed Windpipe", "You cannot speak. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV15"),
    12: ("Lost Ear", "The Lost Ear is gone. Whenever you move further than 4m/yds on foot in a Turn, you cannot take a Move Action on your next Turn. Additionally you take a -4 to Perception Checks involving hearing. Base Death Save Penalty is increased by 1.", "N/A", "Surgery DV17"),
}


def crit(target: str):
    a, b = d(6), d(6)
    table = CRIT_HEAD if target == "head" else CRIT_BODY
    name, effect, quick, treat = table[a + b]
    return {"roll": a + b, "dice": (a, b), "name": name, "effect": effect, "quick": quick, "treat": treat}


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
SEASON_NAMES = {
    "dec-feb": "December to February",
    "mar-may": "March to May",
    "jun-aug": "June to August",
    "sep-nov": "September to November",
}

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


def weather(season: str | None = None):
    """1d6 Temperature + 1d6 Conditions. On 6, 1d10 Strange Condition and a
    separate 1d10 for duration (Interface 2 p.16)."""
    season = season or random.choice(list(SEASONS))
    table = SEASONS[season]
    temp = table[d(6) - 1][0]
    cond = table[d(6) - 1][1]
    out = {"season": season, "season_name": SEASON_NAMES[season], "temp": temp, "cond": cond, "strange": None}
    if cond == "Strange":
        name = STRANGE[d(10) - 1][0]
        if name == "COLD_OR_HEAT":
            name = "Cold Snap" if temp.startswith(("Cold", "Cool")) else "Heat Wave"
        out["strange"] = {"cond": name, "duration": _duration(STRANGE[d(10) - 1][1])}
    return out


# Weather effects, summarized from Interface RED Vol. 2 pp.18-19.
TEMP_EFFECT = {
    "cold": "Exposure (CP:R p.181) if outside or unheated most of the day without proper gear.",
    "cool": "Comfortable. No effect.",
    "warm": "Comfortable. No effect.",
    "hot": "Armor Penalty to REF, DEX and MOVE is 1 worse (e.g. -2 becomes -3).",
}
COND_EFFECT = {
    "Clear": "No effect.",
    "Overcast": "No effect.",
    "Light Rain": "Slick surfaces. GM may apply -1 to fitting Checks (climbing, driving).",
    "Light Rain/Sleet": "Slick surfaces. GM may apply -1 to fitting Checks (climbing, driving).",
    "Heavy Rain": "Slick and low visibility. GM may apply -2 to fitting Checks (Perception, ranged attacks).",
    "Heavy Rain/Sleet": "Slick and low visibility. GM may apply -2 to fitting Checks (Perception, ranged attacks).",
    "Radioactive Windstorm": "Unprotected (no Radiation Suit): exposed to high level radiation (CP:R p.181). Bursts last 1d6 Rounds.",
    "Ash Storm": "Over 1 min without Nasal Filters/Anti-Smog Mask: as a Vial of Poison (CP:R p.355) plus Foreign Object Critical Injury (no Bonus Damage). GM may apply -2.",
    "Flooding": "Streets: a few inches. Below ground: deep. Wading uses 'other form of movement' (CP:R p.169).",
    "Blood Rain": "Roll 1d6. 1-3: acts as Acid Rain. 4-6: once per minute unprotected, as a Vial of Biotoxin (CP:R p.355). GM may apply -1.",
    "Acid Rain": "Each full minute without protection: ablate all worn armor by 1 SP.",
    "Deadly Thunderstorm": "Every 10 min GM rolls 1d6. 4-6: lightning hits the tallest structure or Character for 6d6 plus a flashbang effect. GM may apply -2.",
    "Inversion Smog": "Over 1 min without Nasal Filters/Anti-Smog Mask: as a Vial of Poison (CP:R p.355). GM may apply -4.",
    "Cold Snap": "Below freezing (overrides Temperature). Exposure rules apply (CP:R p.181). Black ice: GM may apply -2 on icy surfaces.",
    "Heat Wave": "Low 100s-110s°F (overrides Temperature). Exposure rules apply. Armor Penalty to REF, DEX and MOVE is 2 worse.",
    "Dust Storm": "Over 5 min without Nasal Filters/Anti-Smog Mask: Foreign Object Critical Injury (no Bonus Damage). GM may apply -2.",
    "Blackout": "Power out across 1d10 blocks: no electricity without a generator, and Agents can't call or reach the Data Pool.",
}
