"""Fixer Bot: Cyberpunk RED Discord bot. Run: python bot.py (token in .env)."""
import asyncio
import os
import random
import re
import textwrap

import discord
from discord import app_commands
from dotenv import load_dotenv

import combat
import dice
import hustle as hustle_tbl
import luck as luck_db
import netmap
import sheets

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = os.environ.get("GUILD_ID")  # optional: instant command sync to one server
GM_ROLE = os.environ.get("GM_ROLE", "Storyteller")  # Discord role allowed to roll for players
SHEETS_ON = os.path.exists(sheets.KEY_FILE)

RED = discord.Color.from_rgb(255, 0, 60)
DARK_RED = discord.Color.from_rgb(120, 0, 20)
YELLOW = discord.Color.from_rgb(252, 238, 10)
CYAN = discord.Color.from_rgb(0, 240, 255)
FOOTER = "FIXER BOT // NIGHT CITY 2045"


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        for key, t in LUCK.items():  # keep LUCK panel buttons working after a restart
            if t.get("msg_id"):
                self.add_view(LuckView(key), message_id=t["msg_id"])
        if GUILD_ID:
            g = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=g)
            await self.tree.sync(guild=g)
        else:
            await self.tree.sync()


bot = Bot()
BAD = "Couldn't read `{}`. Use a format like `1d10+12` or `3d6`."
TARGETS = [app_commands.Choice(name="Body", value="body"), app_commands.Choice(name="Head", value="head")]


def header(kind: str, comment: str = "") -> str:
    return f"▓▒░ {kind}{' // ' + comment if comment else ''} ░▒▓"


def base_embed(i: discord.Interaction, title: str, color: discord.Color) -> discord.Embed:
    e = discord.Embed(title=title, color=color)
    e.set_author(name=i.user.display_name, icon_url=i.user.display_avatar.url)
    e.set_footer(text=FOOTER)
    return e


def big(n: int) -> str:
    return f"```ansi\n\u001b[1;33m  ▶ {n}\u001b[0m\n```"


def roll_color(r: dict) -> discord.Color:
    if not r["explode"]:
        return RED
    return YELLOW if r["explode"].startswith("+") else DARK_RED


def explode_line(r: dict) -> str:
    if not r["explode"]:
        return ""
    if r["explode"].startswith("+"):
        return f"\n⚡ **CRITICAL SUCCESS** ({r['explode']})"
    return f"\n💀 **CRITICAL FAILURE** ({r['explode']})"


def crit_table(c: dict, target: str) -> str:
    w = 34
    rows = [
        ("ROLL", f"2d6 [{c['dice'][0]}, {c['dice'][1]}] = {c['roll']}"),
        ("INJURY", c["name"]),
        ("EFFECT", c["effect"]),
        ("BONUS DMG", "+5 direct to HP"),
        ("QUICK FIX", c["quick"]),
        ("TREATMENT", c["treat"]),
    ]
    lines = [f"\u001b[1;31m╔═ CRITICAL INJURY: {target.upper()} " + "═" * max(0, w - 6 - len(target)) + "\u001b[0m"]
    for k, v in rows:
        wrapped = textwrap.wrap(v, w) or [""]
        for n, chunk in enumerate(wrapped):
            label = f"{k:<10}" if n == 0 else " " * 10
            color = "\u001b[1;33m" if k == "INJURY" else ""
            lines.append(f"\u001b[1;31m║\u001b[0m \u001b[36m{label}\u001b[0m│ {color}{chunk}\u001b[0m")
    lines.append("\u001b[1;31m╚" + "═" * (w + 13) + "\u001b[0m")
    return "```ansi\n" + "\n".join(lines) + "\n```"


# ---------- sheet helpers ----------
import time

_cache: dict = {}  # user_id -> (time, character) for autocomplete


def is_gm(i: discord.Interaction) -> bool:
    m = i.user
    return bool(getattr(m, "guild_permissions", None) and m.guild_permissions.manage_guild) or any(
        r.name == GM_ROLE for r in getattr(m, "roles", []))


async def character_for(i: discord.Interaction, player: discord.Member | None):
    """Return (character, error). Reads the sheet of `player` (GM only) or the caller."""
    if not SHEETS_ON:
        return None, "Sheet linking isn't set up on this bot yet."
    who = player or i.user
    if player and player.id != i.user.id and not is_gm(i):
        return None, f"Only the GM ({GM_ROLE}) can roll for another player."
    sid = sheets.get_link(who.id)
    if not sid:
        return None, f"{who.display_name} hasn't linked a sheet. Use `/link` first."
    try:
        ch = await sheets.read(sid)
    except Exception:
        return None, "Couldn't read that sheet. Is it shared with the bot? (see `/link`)"
    _cache[who.id] = (time.time(), ch)
    return ch, None


async def cached(i: discord.Interaction):
    who = getattr(i.namespace, "player", None) or i.user
    hit = _cache.get(who.id)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    sid = sheets.get_link(who.id) if SHEETS_ON else None
    if not sid:
        return None
    try:
        ch = await sheets.read(sid)
    except Exception:
        return None
    _cache[who.id] = (time.time(), ch)
    return ch


async def skill_auto(i: discord.Interaction, current: str):
    ch = await cached(i)
    q = current.lower()
    roles = {nm.strip().lower(): r for nm, r in ch["roles"]} if ch else {}
    mine, others = [], []
    for k, (label, role, _) in RA.items():  # their own Role Abilities first, with Rank; the rest at the end
        if q in label.lower() or q in role.lower():
            if role.lower() in roles:
                mine.append(app_commands.Choice(name=f"⭐ {label} · {role} {roles[role.lower()]}"[:100], value=f"role:{k}"))
            else:
                others.append(app_commands.Choice(name=f"⭐ {label} ({role}, needs rank:)"[:100], value=f"role:{k}"))
    skills = []
    if ch:
        names = [disp for _, (disp, base) in ch["skills"].items() if q in disp.lower()]
        skills = [app_commands.Choice(name=f"{n} (+{ch['skills'][sheets.norm(n)][1]})", value=n) for n in names]
    return (mine + skills + others)[:25]


async def weapon_auto(i: discord.Interaction, current: str):
    ch = await cached(i)
    if not ch:
        return []
    return [app_commands.Choice(name=f"{w} (+{h}, {d})"[:100], value=w)
            for w, h, d in ch["weapons"] if current.lower() in w.lower()][:25]


def by_line(e: discord.Embed, i: discord.Interaction, ch: dict, player):
    note = f"🗂️ {ch['name']}"
    if player and player.id != i.user.id:
        note += f" (rolled by GM for {player.display_name})"
    e.set_author(name=note, icon_url=(player or i.user).display_avatar.url)


# ---------- Role Ability checks via /check (Core pp.143-162) ----------
RA = {  # key: (label, Role, kind)
    "interface": ("Interface", "Netrunner", "rank"),
    "charismatic": ("Charismatic Impact", "Rockerboy", "rank"),
    "rumors": ("Credibility: Rumors (GM, secret)", "Media", "rumors"),
    "believability": ("Credibility: Believability", "Media", "believe"),
    "backup": ("Backup (call for help)", "Lawman", "backup"),
    "haggle": ("Operator: Haggle", "Fixer", "haggle"),
    "field": ("Field Expertise: Jury-rig", "Tech", "field"),
    "upgrade": ("Upgrade Expertise", "Tech", "maker"),
    "fabrication": ("Fabrication Expertise", "Tech", "maker"),
    "invention": ("Invention Expertise", "Tech", "maker"),
    "pharmaceuticals": ("Pharmaceuticals", "Medtech", "skill:medical tech"),
    "cryosystem": ("Cryosystem Operation", "Medtech", "skill:medical tech"),
}
TECH_SKILLS = ["Basic Tech", "Cybertech", "Electronics/Security Tech", "Weaponstech",
               "Land Vehicle Tech", "Sea Vehicle Tech", "Air Vehicle Tech"]
PRICE_DV = [("Cheap/Everyday", 9, "1 hour"), ("Costly", 13, "6 hours"), ("Premium", 17, "1 day"),
            ("Expensive", 21, "1 week"), ("Very Expensive", 24, "2 weeks"), ("Luxury", 29, "1 month"),
            ("Super Luxury", 29, "1 month per 10,000eb")]  # Core p.149
RUMOR_DV = [(13, "Detailed"), (11, "Substantial"), (9, "Typical"), (7, "Vague")]  # Core p.151, Passive
BACKUP = [  # Core pp.158-159: (max rank, name, stats)
    (2, "Corporate Security: four rent-a-cops on foot", "Combat 8 · SP 7 · HP 20 · MOVE/BODY 4"),
    (4, "Local Beat Cops: four cops", "Combat 10 · SP 7 · HP 25 · MOVE/BODY 5"),
    (7, "Sheriff's Department: two County Mounties", "Combat 14 · SP 13 · HP 35 · MOVE/BODY 4"),
    (8, "Recovery Zone Marshal: one lone Lawman", "Combat 16 · SP 15 · HP 50 · MOVE/BODY 6"),
    (9, "C-SWAT: two Psycho Squad heavy hitters", "Combat 15 · SP 18 · HP 35 · MOVE/BODY 4"),
    (10, "National Law Enforcement / Netwatch", "Combat 14 · SP 11 · HP 35 · MOVE/BODY 6"),
]


def believe_chance(rank: int) -> int:
    """Core pp.152-153: 2 in 10 at Rank 1-2, +1 per two Ranks, 6 at Rank 9, 7 at Rank 10."""
    return {1: 2, 2: 2, 3: 3, 4: 3, 5: 4, 6: 4, 7: 5, 8: 5, 9: 6}.get(rank, 7 if rank >= 10 else 0)


def backup_tier(rank: int) -> int:
    return next(n for n, (mx, _, _) in enumerate(BACKUP) if rank <= mx)


def role_rank(ch: dict | None, role: str):
    if not ch:
        return None
    return max([r for nm, r in ch["roles"] if nm.strip().lower() == role.lower()], default=None)


def role_key(name: str):
    """Match a /check skill: value to a Role Ability (e.g. 'Interface', 'role:backup', 'Haggle')."""
    q = name.strip().lower()
    if q.startswith("role:"):
        q = q[5:]
    if q in RA:
        return q
    for k, (label, _, _) in RA.items():
        if q == label.lower() or label.lower().startswith(q) or q in label.lower():
            return k
    return None


async def tech_skill_auto(i: discord.Interaction, current: str):
    return [app_commands.Choice(name=s, value=s) for s in TECH_SKILLS if current.lower() in s.lower()]


async def do_role(i: discord.Interaction, key: str, dv: int | None = None,
                  audience: app_commands.Choice[int] | None = None,
                  evidence: app_commands.Choice[int] | None = None,
                  price: app_commands.Choice[int] | None = None, tech_skill: str | None = None,
                  backup_group: app_commands.Choice[int] | None = None, rank: int | None = None,
                  mod: int = 0, comment: str = "", player: discord.Member | None = None,
                  secret: bool = False):
    """Role Ability check, reached through /check skill:<ability>."""
    ability = app_commands.Choice(name=RA[key][0], value=key)
    label, role, kind = RA[ability.value]
    ch = None
    if rank is None or kind.startswith("skill") or kind in ("haggle", "field", "maker"):
        ch, err = await character_for(i, player)
        if err and rank is None:
            return await i.response.send_message(
                err + f"\nNo sheet? Add `rank:` (your {role} Rank).", ephemeral=True)
    r_rank = rank if rank is not None else role_rank(ch, role)
    if r_rank is None and not kind.startswith("skill") and kind not in ("field", "maker"):
        return await i.response.send_message(
            f"No **{role}** Role on {ch['name'] if ch else 'your'} sheet. Add `rank:` to roll anyway.", ephemeral=True)

    def skill_base(name):
        if not ch:
            return None
        k = sheets.find(list(ch["skills"]), sheets.norm(name))
        return (ch["skills"][k][0], ch["skills"][k][1]) if k else None

    m = f"{mod:+d}" if mod else ""
    notes, color, desc = [], None, ""
    title = comment or label
    expr = None
    if kind == "rank":  # Rank + 1d10 (Core p.144 / p.199)
        if kind == "rank" and audience:
            dv = audience.value
        expr = f"1d10+{r_rank}{m}"
        notes.append(f"{label} {r_rank} + 1d10")
    elif kind == "rumors":  # GM secretly rolls Credibility + 1d10, twice a week (Core p.151)
        expr = f"1d10+{r_rank}{m}"
        secret = True
    elif kind == "haggle":  # COOL + Trading + Operator + 1d10 (Core p.160)
        sk = skill_base("trading")
        if not sk and rank is None:
            return await i.response.send_message("No Trading skill found. Use `rank:` for your full bonus.", ephemeral=True)
        bonus = (sk[1] if sk else 0) + (r_rank or 0) if rank is None else rank
        expr = f"1d10+{bonus}{m}"
        notes.append(f"Trading {sk[1]} + Operator {r_rank} + 1d10" if sk and rank is None else f"+{bonus} + 1d10")
        notes.append("vs their COOL + Trading + Operator + 1d10. Win: 1 deal of your Operator Rank or lower.")
    elif kind in ("field", "maker"):  # TECH + Tech skill (+ specialty) + 1d10 (Core pp.147-149)
        if rank is not None:
            bonus = rank
            notes.append(f"+{rank} + 1d10")
        else:
            if not tech_skill:
                return await i.response.send_message("Pick `tech_skill` (the skill the item is repaired with).", ephemeral=True)
            sk = skill_base(tech_skill)
            if not sk:
                return await i.response.send_message(f"No `{tech_skill}` on the sheet.", ephemeral=True)
            pts = ch.get("points", {}) if ch else {}
            fe = pts.get("field expertise", 0)
            if kind == "field":  # sheet already adds Field Expertise to these skills (MISC)
                bonus = sk[1]
                notes.append(f"{sk[0]} {sk[1]} (Field Expertise {fe} included) + 1d10")
            else:  # Field Expertise only counts for non-Maker work, so take it back out
                spec = pts.get(f"{ability.value} expertise", 0)
                bonus = sk[1] - fe + spec
                notes.append(f"{sk[0]} {sk[1] - fe} + {label} {spec} + 1d10")
        if kind == "maker" and price:
            n, pdv, t = PRICE_DV[price.value]
            dv = pdv
            notes.append(f"{n}: DV{pdv}, takes {t}. Fail = start over halfway (materials kept).")
        if kind == "field":
            lasts = (ch.get("points", {}).get("field expertise", 0) * 10) if ch and rank is None else None
            notes.append("Temporary repair as an Action, same DV as a normal repair."
                         + (f" Holds {lasts} minutes." if lasts else " Holds 10 min per Rank."))
        expr = f"1d10+{bonus}{m}"
    elif kind.startswith("skill"):  # Medtech specialties are skills on the sheet
        sk = skill_base(kind.split(":", 1)[1])
        if rank is not None:
            sk = (label, rank)
        if not sk:
            return await i.response.send_message(f"No {label} on the sheet. Use `rank:` for your full bonus.", ephemeral=True)
        expr = f"1d10+{sk[1]}{m}"
        notes.append(f"{sk[0]} {sk[1]} + 1d10")

    e = None
    if expr:
        r = dice.roll(expr)
        if not r:
            return await i.response.send_message(BAD.format(expr), ephemeral=True)
        e = base_embed(i, header("ROLE ABILITY", title), roll_color(r))
        desc = big(r["total"]) + f"`{r['text']}`" + explode_line(r)
        if dv is not None:
            ok = r["total"] > dv
            desc += f"\nvs **DV{dv}**: " + ("✅ **SUCCESS**" if ok else "❌ **FAIL**")
            if kind == "rank" and ability.value == "charismatic" and not ok:
                notes.append("Fail: you can't ask these fans for the same favor for a week.")
        if kind == "rumors":
            tier = next((name for d, name in RUMOR_DV if r["total"] > d), None)
            desc += "\n" + (f"📰 Beats **{tier}** rumor (Passive DV{dict((n, d) for d, n in RUMOR_DV)[tier]})"
                             if tier else "📰 No rumor this time.")
            notes.append("GM rolls this secretly, twice a week (Core p.151).")
    elif kind == "believe":  # roll 1d10 under the chance; LUCK can't be used (Core p.152)
        chance = min(10, believe_chance(r_rank) + (evidence.value if evidence else 0))
        roll = dice.d(10)
        ok = roll <= chance
        e = base_embed(i, header("ROLE ABILITY", title), CYAN if ok else DARK_RED)
        desc = (big(roll) + f"`1d10 [{roll}]` · needs **{chance} or lower** ({chance} in 10)\n"
                + ("✅ **They buy it.**" if ok else "❌ **They don't buy it.**"))
        notes.append(f"Credibility {r_rank}" + (f" + evidence {evidence.value}" if evidence and evidence.value else "")
                     + ". No LUCK on this roll.")
    elif kind == "backup":  # roll d10 equal or under Backup Rank (Core p.158)
        tier = backup_group.value if backup_group else backup_tier(r_rank)
        if tier > backup_tier(r_rank):
            return await i.response.send_message("You can only call a group of your Backup Rank or lower.", ephemeral=True)
        roll = dice.d(10)
        ok = roll <= r_rank
        e = base_embed(i, header("ROLE ABILITY", title), CYAN if ok else DARK_RED)
        desc = big(roll) + f"`1d10 [{roll}]` · needs **{r_rank} or lower**\n"
        if ok:
            eta = dice.d(6)
            got = tier
            extra = ""
            if eta == 6:
                if r_rank >= 10 and tier == len(BACKUP) - 1:
                    extra = "\n🎲 Rolled a 6: **two** backup groups arrive!"
                else:
                    got = min(tier + 1, len(BACKUP) - 1)
                    extra = "\n🎲 Rolled a 6: the next level of backup arrives instead!"
            _, name, stats = BACKUP[got]
            desc += f"✅ **Backup is coming** in **{eta}** Round(s) (`1d6 [{eta}]`){extra}\n🚓 **{name}**\n`{stats}`"
        else:
            desc += "❌ **No one answers.** You can try again next Turn."
        notes.append("Abuse it and your Boss will fire or fine you.")
    e.description = desc
    if ch:
        by_line(e, i, ch, player)
    if notes:
        e.add_field(name="ℹ️", value="\n".join(notes)[:1024], inline=False)
    await send(i, e, ch, ephemeral=secret)


@bot.tree.command(name="check", description="Roll dice (1d10+12) or a skill from your linked sheet")
@app_commands.describe(dice_expr="Dice, e.g. 1d10+12 (leave empty if using skill)",
                       skill="Skill from your linked sheet, e.g. Handgun", mod="Extra modifier, e.g. -2",
                       comment="What it's for (optional)", player="GM only: roll from this player's sheet",
                       secret="Only you see the result", dv="DV to beat (optional)",
                       audience="Charismatic Impact: who you're working on",
                       evidence="Believability: verifiable evidence in your story",
                       price="Tech Upgrade/Fabricate/Invent: item's price category (sets DV and time)",
                       tech_skill="Tech Jury-rig/Upgrade/Fabricate/Invent: TECH skill the item is repaired with",
                       backup_group="Lawman Backup: call a lower group than your best",
                       rank="Role Ability Rank, if you have no linked sheet")
@app_commands.rename(dice_expr="dice")
@app_commands.choices(
    audience=[app_commands.Choice(name="Single fan (DV8)", value=8),
              app_commands.Choice(name="Small group, up to 6 (DV10)", value=10),
              app_commands.Choice(name="Huge group (DV12)", value=12)],
    evidence=[app_commands.Choice(name="None", value=0),
              app_commands.Choice(name="1-4 pieces (+1)", value=1),
              app_commands.Choice(name="5+ pieces (+3)", value=3)],
    price=[app_commands.Choice(name=f"{n} (DV{d}, {t})", value=k) for k, (n, d, t) in enumerate(PRICE_DV)],
    backup_group=[app_commands.Choice(name=n.split(":")[0], value=k) for k, (_, n, _) in enumerate(BACKUP)])
@app_commands.autocomplete(skill=skill_auto, tech_skill=tech_skill_auto)
async def check(i: discord.Interaction, dice_expr: str | None = None, skill: str | None = None, mod: int = 0,
                comment: str = "", player: discord.Member | None = None, secret: bool = False,
                dv: int | None = None, audience: app_commands.Choice[int] | None = None,
                evidence: app_commands.Choice[int] | None = None,
                price: app_commands.Choice[int] | None = None, tech_skill: str | None = None,
                backup_group: app_commands.Choice[int] | None = None, rank: int | None = None):
    ch = None
    rk = None
    if skill:  # Role Abilities ride on /check: "role:<key>" from autocomplete, or a typed name no skill matches
        if skill.lower().startswith("role:"):
            rk = role_key(skill)
        else:
            ch0 = await cached(i) if SHEETS_ON else None
            if not (ch0 and sheets.find(list(ch0["skills"]), sheets.norm(skill))):
                rk = role_key(skill)
    if rk:
        return await do_role(i, rk, dv=dv, audience=audience, evidence=evidence, price=price,
                             tech_skill=tech_skill, backup_group=backup_group, rank=rank, mod=mod,
                             comment=comment, player=player, secret=secret)
    ch = None
    if skill:
        ch, err = await character_for(i, player)
        if err:
            return await i.response.send_message(err, ephemeral=True)
        key = sheets.find(list(ch["skills"]), sheets.norm(skill))
        if not key:
            return await i.response.send_message(f"No skill like `{skill}` on {ch['name']}'s sheet.", ephemeral=True)
        disp, base = ch["skills"][key]
        dice_expr = f"1d10+{base}" + (f"{mod:+d}" if mod else "")
        comment = comment or disp
    elif not dice_expr:
        return await i.response.send_message("Give either `dice` (like `1d10+12`) or `skill`.", ephemeral=True)
    elif mod:
        dice_expr += f"{mod:+d}"
    r = dice.roll(dice_expr)
    if not r:
        return await i.response.send_message(BAD.format(dice_expr), ephemeral=True)
    e = base_embed(i, header("SKILL CHECK", comment), roll_color(r))
    if ch:
        by_line(e, i, ch, player)
    e.description = big(r["total"]) + f"`{r['text']}`" + explode_line(r)
    if dv is not None:
        e.description += f"\nvs **DV{dv}**: " + ("✅ **SUCCESS**" if r["total"] > dv else "❌ **FAIL**")
    await send(i, e, ch, ephemeral=secret)


@bot.tree.command(name="dice", description="Dice roll, e.g. 2d6+3 (plain; explode:True for a Core d10)")
@app_commands.describe(dice_expr="Dice, e.g. 2d6+3 or 1d100", comment="What it's for (optional)",
                       explode="A lone 1d10 explodes on 10 / drops on 1, like /check (Core p.130)")
@app_commands.rename(dice_expr="dice")
async def plain_dice(i: discord.Interaction, dice_expr: str, comment: str = "", explode: bool = False):
    r = dice.roll(dice_expr) if explode else dice.damage(dice_expr)  # damage() = plain sum
    if not r:
        return await i.response.send_message(BAD.format(dice_expr), ephemeral=True)
    e = base_embed(i, header("DICE", comment), roll_color(r) if explode and r["explode"] else CYAN)
    e.description = big(r["total"]) + f"`{r['text']}`" + (explode_line(r) if explode else "")
    await i.response.send_message(embed=e)


@bot.tree.command(name="attack", description="Attack + damage; rolls a Critical Injury on 2+ sixes")
@app_commands.describe(target="Body or Head (Aimed Shot)", weapon="Weapon from your linked sheet",
                       attack="Attack dice, e.g. 1d10+14 (if no weapon)", damage="Damage dice, e.g. 3d6 (if no weapon)",
                       at="Who you're shooting at (from the fight tracker)",
                       dv="DV to beat; if given, hit/miss is decided automatically",
                       half_armor="Melee / Martial Arts: ignore half the target's armor",
                       autofire="Autofire multiplier from the weapon's stats (needs dv)",
                       mod="Extra attack modifier, e.g. -8 for Aimed Shot", comment="Weapon/target (optional)",
                       player="GM only: attack with this player's sheet",
                       shots="Separate attacks at the same target (e.g. 2 for a ROF 2 weapon)")
@app_commands.choices(target=TARGETS, autofire=[app_commands.Choice(name="x3 (SMG, Machine Pistol 3)", value=3),
                                                app_commands.Choice(name="x4 (Assault Rifle, Autofire 4)", value=4),
                                                app_commands.Choice(name="x5 (Autofire 5, Interface RED 5)", value=5)])
@app_commands.autocomplete(weapon=weapon_auto)
async def attack(i: discord.Interaction, target: app_commands.Choice[str], weapon: str | None = None,
                 attack: str | None = None, damage: str | None = None, at: str | None = None,
                 dv: int | None = None, half_armor: bool = False,
                 autofire: app_commands.Choice[int] | None = None, mod: int = 0, comment: str = "",
                 player: discord.Member | None = None, shots: app_commands.Range[int, 1, 4] = 1):
    ch = None
    if weapon:
        ch, err = await character_for(i, player)
        if err:
            return await i.response.send_message(err, ephemeral=True)
        key = sheets.find([w for w, _, _ in ch["weapons"]], weapon)
        if not key:
            return await i.response.send_message(f"No weapon like `{weapon}` on {ch['name']}'s sheet.", ephemeral=True)
        wn, hit, dmg_expr = next(w for w in ch["weapons"] if w[0] == key)
        if autofire and not attack and "autofire" in ch["skills"]:
            attack = f"1d10+{ch['skills']['autofire'][1]}"  # Autofire uses REF + Autofire skill
        attack = attack or f"1d10+{hit}"
        damage = damage or dmg_expr
        comment = comment or wn
    if autofire and shots > 1:
        return await i.response.send_message("Autofire is one attack. Leave `shots` at 1.", ephemeral=True)
    if autofire and dv is None:
        return await i.response.send_message("Autofire needs a `dv` (from the Autofire range table).", ephemeral=True)
    if not attack or (not damage and not autofire):
        return await i.response.send_message("Give a `weapon` from your sheet, or both `attack` and `damage`.", ephemeral=True)
    fight, tgt = None, None
    if at:
        fight = FIGHTS.get(str(i.channel_id))
        tgt = combat.find(fight, at) if fight else None
        if not tgt:
            return await i.response.send_message(f"No one called `{at}` in this channel's fight.", ephemeral=True)
    if mod:
        attack += f"{mod:+d}"

    # Roll every shot: its own attack roll, damage roll and crit check (Core: each ROF attack is separate)
    rolls = []
    for _ in range(shots):
        a = dice.roll(attack)
        if not a:
            return await i.response.send_message(BAD.format(attack), ephemeral=True)
        if autofire:
            af = combat.autofire(a["total"], dv, autofire.value)
            dmg_total = af["damage"] if af["hit"] else 0
            dmg_text = (f"2d6 [{af['dice'][0]}, {af['dice'][1]}] × {af['mult']}" if af["hit"]
                        else f"Missed DV{dv}")
            is_crit = af["hit"] and af["crit"]
        elif dv is not None and a["total"] <= dv:  # missed the DV: no damage, no crit (defender wins ties)
            dmg_total, dmg_text, is_crit = 0, f"Missed DV{dv}", False
        else:
            dmg = dice.damage(damage)
            if not dmg:
                return await i.response.send_message(BAD.format(damage), ephemeral=True)
            dmg_total, dmg_text, is_crit = dmg["total"], dmg["text"], dmg["crit"]
        rolls.append({"a": a, "dmg": dmg_total, "dmg_text": dmg_text,
                      "crit": dice.crit(target.value) if is_crit else None})

    title = f"{comment} → {tgt['name']}" if tgt and comment else (f"→ {tgt['name']}" if tgt else comment)
    if shots > 1:
        title = (title + f" ×{shots}").strip()
    a0 = rolls[0]["a"]
    e = base_embed(i, header("AUTOFIRE" if autofire else "ATTACK", title),
                   roll_color(a0) if shots == 1 and a0["explode"] else RED)
    if ch:
        by_line(e, i, ch, player)
    if shots == 1:
        r = rolls[0]
        hit_line = f"`{a0['text']}`" + explode_line(a0) + (f"\nvs **DV{dv}**" if dv is not None else "")
        e.add_field(name="🎯 TO HIT", value=big(a0["total"]) + hit_line, inline=True)
        e.add_field(name=f"💥 DAMAGE ({target.name})", value=big(r["dmg"]) + f"`{r['dmg_text']}`", inline=True)
        if r["crit"]:
            e.add_field(name="​", value=crit_table(r["crit"], target.name), inline=False)
    else:
        for k, r in enumerate(rolls, 1):
            e.add_field(name=f"SHOT {k}", value=(
                f"🎯 **{r['a']['total']}** `{r['a']['text']}`" + explode_line(r["a"]) +
                f"\n💥 **{r['dmg']}** `{r['dmg_text']}`" + (f"\n☠️ **{r['crit']['name']}**" if r["crit"] else "")),
                inline=True)
        if dv is not None:
            e.add_field(name="​", value=f"vs **DV{dv}** ({target.name})", inline=False)
        for k, r in enumerate(rolls, 1):
            if r["crit"]:
                e.add_field(name=f"☠️ SHOT {k}", value=crit_table(r["crit"], target.name), inline=False)

    if not tgt:
        return await send(i, e, ch)
    atk = AttackState(str(i.channel_id), tgt, target.value, half_armor, rolls)
    if dv is not None:  # range checked automatically, per shot (defender wins ties)
        for sh in atk.shots:
            sh["hit"] = sh["atk"] > dv and sh["dmg"] > 0 if autofire else sh["atk"] > dv
        e.add_field(name="⏳", value="…", inline=False)
        view, status, ping = await atk.after_range(i.channel)
        set_status(e, *status)
        return await send(i, e, ch, view=view, content=ping(atk.ping(i.guild)) if ping else None)
    e.add_field(name="⏳ GM", value="Hit or miss? (range)", inline=False)
    await send(i, e, ch, view=RangeView(atk))


# ---------- portraits ----------
PORTRAIT_DIR = "portraits"
IMG_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def portrait_path(sheet_id: str):
    for ext in IMG_TYPES.values():
        p = os.path.join(PORTRAIT_DIR, f"{sheet_id}.{ext}")
        if os.path.exists(p):
            return p
    return None


async def send(i: discord.Interaction, e: discord.Embed, ch=None, ephemeral: bool = False, view=None,
               content: str | None = None):
    """Send an embed, adding the character's portrait as a thumbnail if there is one."""
    kw = {"embed": e, "ephemeral": ephemeral}
    if content:
        kw["content"] = content
    if view is not None:
        kw["view"] = view
    path = portrait_path(ch["id"]) if ch else None
    if path:
        fname = "portrait" + os.path.splitext(path)[1]
        e.set_thumbnail(url=f"attachment://{fname}")
        kw["file"] = discord.File(path, filename=fname)
    await i.response.send_message(**kw)


@bot.tree.command(name="portrait", description="Set your character's picture (leave empty to remove it)")
@app_commands.describe(image="PNG/JPG/GIF/WEBP, max 8 MB")
async def portrait(i: discord.Interaction, image: discord.Attachment | None = None):
    sid = sheets.get_link(i.user.id) if SHEETS_ON else None
    if not sid:
        return await i.response.send_message("Link your sheet first with `/link`.", ephemeral=True)
    os.makedirs(PORTRAIT_DIR, exist_ok=True)
    old = portrait_path(sid)
    if image is None:
        if old:
            os.remove(old)
        return await i.response.send_message("🗑️ Portrait removed.", ephemeral=True)
    ext = IMG_TYPES.get((image.content_type or "").split(";")[0])
    if not ext:
        return await i.response.send_message("Please upload a PNG, JPG, GIF or WEBP image.", ephemeral=True)
    if image.size > 8 * 1024 * 1024:
        return await i.response.send_message("That image is over 8 MB. Try a smaller one.", ephemeral=True)
    data = await image.read()
    if old:
        os.remove(old)
    with open(os.path.join(PORTRAIT_DIR, f"{sid}.{ext}"), "wb") as f:
        f.write(data)
    e = discord.Embed(title="▓▒░ PORTRAIT SAVED ░▒▓", color=CYAN, description="This now shows on your rolls.")
    e.set_footer(text=FOOTER)
    await send(i, e, {"id": sid}, ephemeral=True)


# ---------- linking ----------
@bot.tree.command(name="link", description="Link your character sheet (Google Sheets) to your Discord account")
@app_commands.describe(sheet_url="Your sheet's link (share it with the bot's email first)")
async def link(i: discord.Interaction, sheet_url: str):
    if not SHEETS_ON:
        return await i.response.send_message("Sheet linking isn't set up on this bot yet.", ephemeral=True)
    sid = sheets.sheet_id_from(sheet_url)
    if not sid:
        return await i.response.send_message("That doesn't look like a Google Sheets link.", ephemeral=True)
    await i.response.defer(ephemeral=True)
    try:
        ch = await sheets.read(sid)
    except Exception:
        return await i.followup.send(
            f"I can't open that sheet. In Google Sheets click **Share**, add\n`{sheets.service_email()}`\n"
            "as **Viewer**, then run `/link` again.", ephemeral=True)
    sheets.set_link(i.user.id, sid)
    _cache[i.user.id] = (time.time(), ch)
    roles = ", ".join(f"{r} {k}" for r, k in ch["roles"]) or "no Role set"
    await i.followup.send(f"✅ Linked to **{ch['name']}** ({roles}). Try `/check skill:` now.", ephemeral=True)


@bot.tree.command(name="sheet", description="Show which character you're linked to")
@app_commands.describe(player="GM only: check this player's link")
async def sheet(i: discord.Interaction, player: discord.Member | None = None):
    await i.response.defer(ephemeral=True)
    who = player or i.user
    sid = sheets.get_link(who.id) if SHEETS_ON else None
    if not sid:
        return await i.followup.send(f"{who.display_name} isn't linked. Use `/link`.", ephemeral=True)
    ch, err = await character_for(i, player)
    if err:
        return await i.followup.send(err, ephemeral=True)
    roles = ", ".join(f"{r} (Rank {k})" for r, k in ch["roles"]) or "no Role set"
    await i.followup.send(
        f"🗂️ **{ch['name']}**: {roles}\n{len(ch['skills'])} skills, {len(ch['weapons'])} weapons\n"
        f"<https://docs.google.com/spreadsheets/d/{sid}>", ephemeral=True)


# ---------- hustle ----------
@bot.tree.command(name="hustle", description="Roll a week of Hustle (needs 7 free days). Core p.381")
@app_commands.describe(role="Your Role (auto from linked sheet)", rank="Role Ability Rank (auto from linked sheet)",
                       player="GM only: hustle for this player")
@app_commands.choices(role=[app_commands.Choice(name=r, value=r) for r in hustle_tbl.ROLES])
async def hustle(i: discord.Interaction, role: app_commands.Choice[str] | None = None,
                 rank: app_commands.Range[int, 1, 10] | None = None, player: discord.Member | None = None):
    ch = None
    if role is None or rank is None:
        ch, err = await character_for(i, player)
        if err:
            return await i.response.send_message(err + " Or pick `role` and `rank` yourself.", ephemeral=True)
        roles = [(hustle_tbl.ROLES[[x.lower() for x in hustle_tbl.ROLES].index(r.lower())], k)
                 for r, k in ch["roles"] if r.lower() in [x.lower() for x in hustle_tbl.ROLES]]
        if role:
            roles = [x for x in roles if x[0] == role.value] or [(role.value, rank or 1)]
        if not roles:
            return await i.response.send_message("No Role found on your sheet. Pick `role` and `rank`.", ephemeral=True)
        rname, rrank = max(roles, key=lambda x: x[1])  # highest-ranked Role
        rrank = rank or rrank or 1
    else:
        rname, rrank = role.value, rank
    roll = dice.d(6)
    what, eb = hustle_tbl.hustle(rname, rrank, roll)
    e = base_embed(i, header("HUSTLE", f"{rname} Rank {rrank}"), YELLOW if eb >= 500 else (DARK_RED if eb == 0 else RED))
    if ch:
        by_line(e, i, ch, player)
    e.description = f"```ansi\n\u001b[1;33m  ▶ {eb}eb\u001b[0m\n```*{what}*\n`1d6 [{roll}]`"
    e.set_footer(text=f"{FOOTER} // One week (7 free days). Add the eddies to your Ledger.")
    await send(i, e, ch)


@bot.tree.command(name="crit", description="Roll on the Critical Injury table")
@app_commands.choices(target=TARGETS)
async def crit(i: discord.Interaction, target: app_commands.Choice[str]):
    e = base_embed(i, header("CRITICAL INJURY", target.name), DARK_RED)
    e.description = crit_table(dice.crit(target.value), target.name)
    await i.response.send_message(embed=e)


# ---------- Weather: anchor-style broadcast (generic DJ lines, no new lore) ----------
SEASON_WORD = {"dec-feb": "Winter", "mar-may": "Spring", "jun-aug": "Summer", "sep-nov": "Fall"}

OPENERS = [
    "Gooood morning, Night City!",
    "Rise and grind, chooms!",
    "Wake up, Night City, it's your weather update!",
    "This is 107.3 Morro Rock Radio, and you're tuned in to the forecast!",
    "Morning, chooms. Coffee in one hand, smart gun in the other? Good. Here's your weather.",
]
CONDITION = {
    "Clear": [
        "Skies are **Clear** today, so you'll actually see the sun for once. Enjoy it while it lasts.",
        "Not a cloud in sight. We're looking at **Clear** skies all day long.",
    ],
    "Overcast": [
        "Clouds are rolling in, so expect it **Overcast** all day.",
        "Gray on gray out there, chooms. It's **Overcast**, so don't count on seeing the sun.",
    ],
    "Light Rain": [
        "There's a **Light Rain** coming down. Nothing serious, but your synthleather won't thank you.",
        "Grab an umbrella. We've got **Light Rain** drizzling over the city.",
    ],
    "Light Rain/Sleet": [
        "Expect **Light Rain and Sleet** today. It's slick out there, so watch your step.",
        "A cold **Light Rain/Sleet** mix is on tap. Bundle up.",
    ],
    "Heavy Rain": [
        "It's coming down hard today with **Heavy Rain** all over the city. Visibility's garbage, so drive careful.",
        "Batten down the hatches, chooms. **Heavy Rain** is hammering the streets.",
    ],
    "Heavy Rain/Sleet": [
        "**Heavy Rain and Sleet** are pounding the city. Stay indoors if you can.",
        "Nasty one out there, with **Heavy Rain/Sleet** all day. Roads are a skating rink.",
    ],
}
CLOSERS = [
    "Stay frosty out there.",
    "Dress for it. Or don't. Your funeral.",
    "That's the forecast. Now back to the music!",
    "Check twice before you step outside.",
    "Stay safe, stay chromed, stay tuned.",
]
BREAKING = [
    "🚨 **BREAKING WEATHER ALERT!** Chooms, drop what you're doing.",
    "🚨 **EMERGENCY BROADCAST!** We interrupt your regularly scheduled programming.",
    "🚨 **ALERT, ALERT!** This one's serious, Night City.",
]


def temp_text(t: str) -> tuple[str, str]:
    """'Cold (Around 35°F/2°C)' -> ('cold', '35°F / 2°C')."""
    m = re.match(r"(\w+) \(Around (.+?)/(.+?)\)", t)
    return (m.group(1).lower(), f"{m.group(2)} / {m.group(3)}") if m else (t, t)


def u(x: str) -> str:
    return f"__**{x}**__"


def info_table(rows, title: str) -> str:
    w = 34
    lines = [f"\u001b[1;36m╔═ {title} " + "═" * max(0, w + 9 - len(title)) + "\u001b[0m"]
    for k, v in rows:
        for n, chunk in enumerate(textwrap.wrap(v, w) or [""]):
            label = f"{k:<11}" if n == 0 else " " * 11
            lines.append(f"\u001b[1;36m║\u001b[0m \u001b[33m{label}\u001b[0m│ {chunk}")
    lines.append("\u001b[1;36m╚" + "═" * (w + 14) + "\u001b[0m")
    return "```ansi\n" + "\n".join(lines) + "\n```"


@bot.tree.command(name="weather", description="Roll Night City weather (Interface RED Vol. 2)")
@app_commands.describe(season="In-game months (random if empty)")
@app_commands.choices(season=[app_commands.Choice(name=v, value=k) for k, v in dice.SEASON_NAMES.items()])
async def weather(i: discord.Interaction, season: app_commands.Choice[str] | None = None):
    w = dice.weather(season.value if season else None)
    s = w["strange"]
    word = SEASON_WORD[w["season"]]
    feel, temp = temp_text(w["temp"])
    temp_eff = dice.TEMP_EFFECT.get(feel, "")
    # Cold Snap / Heat Wave override the Temperature roll (Interface 2 p.18-19)
    if s and s["cond"] == "Cold Snap":
        feel, temp, temp_eff = "freezing", "below 32°F / 0°C", "Overridden by Cold Snap."
    elif s and s["cond"] == "Heat Wave":
        feel, temp, temp_eff = "scorching", "100-110°F / 38-43°C", "Overridden by Heat Wave."
    intro = (f"{random.choice(OPENERS)} Another {u(word)} day out there, and it's feeling {u(feel)}, "
             f"with temps sitting around {u(temp)}.")
    if s:
        body = (f"{_ub(random.choice(BREAKING))} We've got {u(s['cond'].upper())} hitting the city, "
                f"and it's expected to last {u(s['duration'])}. Get indoors, seal the windows, and do NOT go out "
                f"unless you have to.")
        color, cond = YELLOW, s["cond"]
    else:
        body = _ub(random.choice(CONDITION.get(w["cond"], [f"Expect **{w['cond']}** today."])))
        color, cond = CYAN, w["cond"]
    rows = [("SEASON", f"{word} ({w['season_name']})"), ("TEMP", temp), ("WEATHER", cond)]
    if s:
        rows.append(("DURATION", s["duration"]))
    rows += [("TEMP FX", temp_eff), ("WEATHER FX", dice.COND_EFFECT.get(cond, "See Interface RED Vol. 2"))]
    e = discord.Embed(title="📻 107.3 MORRO ROCK RADIO // WEATHER", color=color,
                      description=f"*{intro} {body} {random.choice(CLOSERS)}*\n" + info_table(rows, "FORECAST DATA"))
    e.set_footer(text=f"{FOOTER} // Interface RED Vol. 2, pp.16-19")
    await i.response.send_message(embed=e)


def _ub(text: str) -> str:
    """Turn **x** into __**x**__."""
    return re.sub(r"\*\*(.+?)\*\*", r"__**\1**__", text)


# ---------- combat tracker ----------
FIGHTS = combat.load_all()


def save_fights():
    combat.save_all(FIGHTS)


def fight_of(i: discord.Interaction):
    return FIGHTS.get(str(i.channel_id))


def hp_bar(c: dict, width: int = 10) -> str:
    frac = max(0, min(1, c["hp"] / c["max_hp"])) if c["max_hp"] else 0
    n = round(frac * width)
    return "▰" * n + "▱" * (width - n)


TAGS = {"Unhurt": ("OK", "\u001b[1;32m"), "Lightly Wounded": ("LIGHT", "\u001b[1;32m"),
        "Seriously Wounded": ("SERIOUS", "\u001b[1;33m"), "Mortally Wounded": ("MORTAL", "\u001b[1;31m"),
        "Dead": ("DEAD", "\u001b[1;31m")}


# Side colors, all bold: PCs blue, Allies cyan, Enemies red (blue vs red).
# Active turn = dark highlight bar (background 40) behind the name; Discord draws 45 as pink.
SIDE_COL = {"pc": "34", "ally": "36", "enemy": "31"}


def unit_name(c: dict) -> str:
    """Name for turn announcements: the group's name for grouped NPCs."""
    return c.get("group") or c["name"]


def side(c: dict) -> str:
    return "pc" if not c["npc"] else ("ally" if c.get("ally") else "enemy")


def tracker_text(fight: dict, gm: bool = False, only: list | None = None) -> str:
    """HUD / threat board tracker in neon ANSI colors. `only` = just these combatants (/init gm name:)."""
    Y, R, C, M, G, W, X = ("\u001b[1;33m", "\u001b[1;31m", "\u001b[1;36m", "\u001b[1;35m",
                           "\u001b[1;32m", "\u001b[1;37m", "\u001b[0m")
    cs = fight["combatants"]
    shown = only if only is not None else cs
    cur = cs[fight["turn"]] if 0 <= fight["turn"] < len(cs) else None
    w = max([len(c["name"]) + (3 if c.get("group") else 0) for c in shown]
            + [len(c["group"]) + 4 for c in shown if c.get("group")] + [6])
    rnd = f"ROUND {fight['round']:02d}" if fight["round"] else "STANDBY"
    act = f" // ACTIVE: {unit_name(cur).upper()}" if cur else " // GM: /init next"
    lines = [f"{R}◢◤ COMBAT // {rnd}{act} ◢◤{X}" + (f" {M}[GM VIEW]{X}" if gm else "")]
    seen_groups = set()
    for c in shown:
        state, _ = combat.wound(c)
        tag, tcol = TAGS[state]
        g = c.get("group")
        if g and g not in seen_groups:  # group header row: one shared Initiative slot
            seen_groups.add(g)
            is_cur = combat.same_unit(c, cur)
            mark = f"{Y}▶{X}" if is_cur else " "
            hcol = f"\u001b[1;{'40;' if is_cur else ''}{SIDE_COL[side(c)]}m"
            label = f"{g.upper()} ×{len(combat.group_members(fight, g))}"
            lines.append(f"{mark} {hcol}{c['init']:>2} {label:<{w}}{X}")
        if g:
            ncol = f"\u001b[1;{SIDE_COL[side(c)]}m"
            row = f"  {ncol}   └ {c['name'].upper():<{w - 2}}{X}"
        else:
            is_cur = c is cur
            mark = f"{Y}▶{X}" if is_cur else " "
            ncol = f"\u001b[1;{'40;' if is_cur else ''}{SIDE_COL[side(c)]}m"  # bold side color; dark bar if active
            row = f"{mark} {ncol}{c['init']:>2} {c['name'].upper():<{w}}{X}"
        if c["npc"] and not gm:
            row += f" {tcol}[{tag}]{X}"
        else:
            row += (f" {tcol}{hp_bar(c)}{X} {W}{c['hp']:>3}/{c['max_hp']:<3}{X}"
                    f" {W}SP {c['sp_head']}|{c['sp_body']}{X}")
            if tag not in ("OK", "LIGHT"):
                row += f" {tcol}[{tag}]{X}"
            if c["hp"] < 1 and not c["dead"]:
                row += f" {R}DS+{c['penalty']}{X}"
        if c["crits"]:
            row += f" {R}☠ " + ", ".join(c["crits"]) + X
        lines.append(row)
    if not cs:
        lines.append(f"{W}No one yet. Players: /init join{X}")
    if fight["log"] and only is None:
        lines.append(f"{M}" + "─" * (w + 30) + X)
        lines += [f"{W}› {t[:90]}{X}" for t in fight["log"][-2:]]
    text = "```ansi\n" + "\n".join(lines) + "\n```"
    while len(text) > 1850 and len(lines) > 2:  # too long for Discord: cut from the bottom, say so
        lines.pop(-1)
        text = "```ansi\n" + "\n".join(lines + [f"{R}… cut off: /init gm name:{X}"]) + "\n```"
    return text


PIN_WARNED: set = set()


async def try_pin(channel, msg):
    """Pin a message; if the bot lacks Pin Messages, say so once per channel instead of failing silently."""
    try:
        await msg.pin()
    except discord.HTTPException:
        if channel.id not in PIN_WARNED:
            PIN_WARNED.add(channel.id)
            try:
                await channel.send("⚠️ I couldn't pin that. Give **Fixer Bot** the **Pin Messages** permission "
                                   "in this channel so the tracker/map stays in the pins.")
            except discord.HTTPException:
                pass


def reap_dead(fight: dict):
    """House rule: dead NPCs leave the Initiative (PCs stay, marked dead). Undo snapshots keep them.
    The combatant holding the current turn leaves after the turn moves on."""
    cs = fight["combatants"]
    cur = cs[fight["turn"]] if 0 <= fight["turn"] < len(cs) else None
    for c in [c for c in cs if c["npc"] and c["dead"] and c is not cur]:
        combat.remove(fight, c)
        log(fight, f"☠ {c['name']} died")


async def refresh(channel, key: str):
    """Update the pinned tracker in place (or post + pin a new one)."""
    fight = FIGHTS.get(key)
    if not fight or channel is None:
        return
    before = len(fight["combatants"])
    reap_dead(fight)
    if len(fight["combatants"]) != before:
        save_fights()
    text = tracker_text(fight)
    if fight.get("msg_id"):
        try:
            await channel.get_partial_message(fight["msg_id"]).edit(content=text, embed=None)
            return
        except discord.HTTPException:
            pass
    try:
        msg = await channel.send(text)
        fight["msg_id"] = msg.id
        save_fights()
        await try_pin(channel, msg)
    except discord.HTTPException:
        pass


def log(fight: dict, text: str):
    fight["log"] = (fight["log"] + [text])[-10:]


async def apply_attack(channel, key: str, p: dict) -> str:
    fight = FIGHTS.get(key)
    c = combat.find(fight, p["target"]) if fight else None
    if not c:
        return "Target is no longer in the fight."
    combat.snapshot(fight)
    r = combat.apply_hit(c, p["dmg"], p["loc"], p["half"], p["crit"])
    state, eff = combat.wound(c)
    parts = [f"**{c['name']}** takes {r['through']} (SP {r['sp_used']})" + (", armor ablated" if r["ablated"] else "")]
    if r["crit"]:
        parts.append(f"☠️ **{r['crit']['name']}** +5" + (" (Mortally Wounded: automatic crit)" if r["forced_crit"] else ""))
    parts.append(f"→ **{state}**" + (f" ({eff})" if eff else ""))
    text = "\n".join(parts)
    log(fight, text.replace("\n", " "))
    save_fights()
    await refresh(channel, key)
    return text


def set_status(e: discord.Embed, name: str, value: str):
    """The last embed field is always the attack's status line."""
    e.set_field_at(len(e.fields) - 1, name=name, value=value, inline=False)


class AttackState:
    """One /attack at a tracked target. Table house rule: GM checks range (Hit/Miss) first;
    then a REF 8+ target may dodge each hit with Evasion (defender wins ties, Core)."""

    def __init__(self, key: str, tgt: dict, loc: str, half: bool, rolls: list):
        self.key, self.target, self.uid = key, tgt["name"], tgt.get("uid")
        self.npc, self.can_dodge = tgt["npc"], combat.can_dodge(tgt)
        self.loc, self.half = loc, half
        self.shots = [{"n": k, "atk": r["a"]["total"], "dmg": r["dmg"], "crit": r["crit"], "hit": True,
                       "dodged": False} for k, r in enumerate(rolls, 1)]
        self.done = False

    @property
    def multi(self) -> bool:
        return len(self.shots) > 1

    def hits(self):
        return [s for s in self.shots if s["hit"]]

    def ping(self, guild) -> str | None:
        if self.uid:
            return f"<@{self.uid}>"
        role = discord.utils.get(guild.roles, name=GM_ROLE) if guild else None
        return role.mention if role else None

    async def apply(self, channel) -> str:
        fight = FIGHTS.get(self.key)
        c = combat.find(fight, self.target) if fight else None
        if not c:
            return "Target is no longer in the fight."
        landed = [s for s in self.hits() if not s["dodged"]]
        lines = [f"Shot {s['n']}: 🌀 dodged" for s in self.hits() if s["dodged"]] if self.multi else []
        if landed:
            combat.snapshot(fight)  # one undo step for the whole attack
        for s in landed:  # in order, so armor ablation stacks between shots
            r = combat.apply_hit(c, s["dmg"], self.loc, self.half, s["crit"])
            line = f"**{c['name']}** takes {r['through']} (SP {r['sp_used']})" + (", armor ablated" if r["ablated"] else "")
            if r["crit"]:
                line += f"\n☠️ **{r['crit']['name']}** +5" + (" (Mortally Wounded: automatic crit)" if r["forced_crit"] else "")
            lines.append((f"Shot {s['n']}: " if self.multi else "") + line)
        state, eff = combat.wound(c)
        if landed:
            lines.append(f"→ **{state}**" + (f" ({eff})" if eff else ""))
        text = "\n".join(lines) or "No damage."
        log(fight, text.replace("\n", " "))
        save_fights()
        await refresh(channel, self.key)
        return text

    async def after_range(self, channel):
        """Range decided. Returns (view, (status name, value), ping content)."""
        hits = self.hits()
        if not hits:
            self.done = True
            return None, ("❌ MISS", "No damage."), None
        miss_note = ""
        if self.multi:
            miss_note = "Hits: " + ", ".join(f"shot {s['n']}" for s in hits) + "\n"
        if self.can_dodge:
            who = "the GM" if self.npc else self.target
            if len(hits) == 1:
                how = (f"Roll `/check skill: Evasion`. **{hits[0]['atk']} or higher**? Press **Dodged**. "
                       f"Lower? Press **Take it**. (Ties go to the defender: a tie is a dodge.)")
            else:
                how = ("Roll `/check skill: Evasion` once per shot. Tap a shot only if your Evasion is "
                       "**equal or higher** than its attack (ties go to the defender), then **Confirm**.")
            return (DodgeView(self), (f"🌀 {self.target.upper()} CAN DODGE", miss_note + how),
                    (lambda p: f"🌀 {p}: **{self.target}** is hit! Dodge? ({who} decides)" if p else None))
        self.done = True
        return None, ("✅ HIT", miss_note + await self.apply(channel)), None


class _AtkView(discord.ui.View):
    def __init__(self, atk: AttackState):
        super().__init__(timeout=None)
        self.atk = atk

    async def _done(self, i: discord.Interaction, name: str, value: str, view=None, ping=None):
        e = i.message.embeds[0]
        set_status(e, name, value)
        await i.response.edit_message(embed=e, view=view, attachments=i.message.attachments)
        if ping and callable(ping):
            content = ping(self.atk.ping(i.guild))
            if content:
                await i.channel.send(content, reference=i.message, mention_author=False)

    async def _after_range(self, i: discord.Interaction):
        view, status, ping = await self.atk.after_range(i.channel)
        await self._done(i, *status, view=view, ping=ping)


class RangeView(_AtkView):
    """GM decides Hit/Miss for range. Multi-shot: tap shots to toggle, then Confirm."""

    def __init__(self, atk: AttackState):
        super().__init__(atk)
        if atk.multi:
            for sh in atk.shots:
                self.add_item(self._toggle(sh))
            confirm = discord.ui.Button(label="Confirm", emoji="✔️", style=discord.ButtonStyle.primary, row=1)
            confirm.callback = self._confirm
            self.add_item(confirm)
        else:
            hit = discord.ui.Button(label="Hit", emoji="✅", style=discord.ButtonStyle.success)
            miss = discord.ui.Button(label="Miss", emoji="❌", style=discord.ButtonStyle.secondary)
            hit.callback, miss.callback = self._hit, self._miss
            self.add_item(hit)
            self.add_item(miss)

    async def _guard(self, i: discord.Interaction) -> bool:
        if self.atk.done:
            await i.response.send_message("This attack is already resolved.", ephemeral=True)
            return False
        if not is_gm(i):
            await i.response.send_message(f"Only the GM ({GM_ROLE}) decides hits.", ephemeral=True)
            return False
        return True

    def _toggle(self, sh: dict):
        b = discord.ui.Button()

        def paint():
            b.label = f"Shot {sh['n']} ({sh['atk']}): {'HIT' if sh['hit'] else 'MISS'}"
            b.style = discord.ButtonStyle.success if sh["hit"] else discord.ButtonStyle.secondary

        async def cb(i: discord.Interaction):
            if await self._guard(i):
                sh["hit"] = not sh["hit"]
                paint()
                await i.response.edit_message(view=self)
        paint()
        b.callback = cb
        return b

    async def _confirm(self, i: discord.Interaction):
        if await self._guard(i):
            await self._after_range(i)

    async def _hit(self, i: discord.Interaction):
        if await self._guard(i):
            self.atk.shots[0]["hit"] = True
            await self._after_range(i)

    async def _miss(self, i: discord.Interaction):
        if await self._guard(i):
            self.atk.shots[0]["hit"] = False
            await self._after_range(i)


class DodgeView(_AtkView):
    """Target (or GM) marks which hits were dodged. One hit: Dodged / Take it. More: toggles + Confirm."""

    def __init__(self, atk: AttackState):
        super().__init__(atk)
        hits = atk.hits()
        if len(hits) > 1:
            for sh in hits:
                self.add_item(self._toggle(sh))
            confirm = discord.ui.Button(label="Confirm", emoji="✔️", style=discord.ButtonStyle.primary, row=1)
            confirm.callback = self._confirm
            self.add_item(confirm)
        else:
            dodged = discord.ui.Button(label="Dodged", emoji="🌀", style=discord.ButtonStyle.primary)
            take = discord.ui.Button(label="Take it", emoji="🛡️", style=discord.ButtonStyle.secondary)
            dodged.callback, take.callback = self._dodged, self._take
            self.add_item(dodged)
            self.add_item(take)

    async def _guard(self, i: discord.Interaction) -> bool:
        if self.atk.done:
            await i.response.send_message("This attack is already resolved.", ephemeral=True)
            return False
        if not (is_gm(i) or (self.atk.uid is not None and i.user.id == self.atk.uid)):
            await i.response.send_message("Only the target or the GM can answer this.", ephemeral=True)
            return False
        return True

    def _toggle(self, sh: dict):
        b = discord.ui.Button()

        def paint():
            b.label = f"Shot {sh['n']} ({sh['atk']}): {'DODGED' if sh['dodged'] else 'HIT'}"
            b.style = discord.ButtonStyle.primary if sh["dodged"] else discord.ButtonStyle.danger

        async def cb(i: discord.Interaction):
            if await self._guard(i):
                sh["dodged"] = not sh["dodged"]
                paint()
                await i.response.edit_message(view=self)
        paint()
        b.callback = cb
        return b

    async def _resolve(self, i: discord.Interaction):
        self.atk.done = True
        result = await self.atk.apply(i.channel)
        landed = [s for s in self.atk.hits() if not s["dodged"]]
        name = "🌀 DODGED" if not landed else ("✅ HIT" if len(landed) == len(self.atk.hits()) else "✅ PARTLY DODGED")
        await self._done(i, name, result)

    async def _confirm(self, i: discord.Interaction):
        if await self._guard(i):
            await self._resolve(i)

    async def _dodged(self, i: discord.Interaction):
        if await self._guard(i):
            self.atk.hits()[0]["dodged"] = True
            await self._resolve(i)

    async def _take(self, i: discord.Interaction):
        if await self._guard(i):
            await self._resolve(i)


class DeathSaveView(discord.ui.View):
    def __init__(self, key: str, name: str):
        super().__init__(timeout=None)
        self.key, self.name = key, name

    @discord.ui.button(label="Roll Death Save", emoji="💀", style=discord.ButtonStyle.danger)
    async def roll(self, i: discord.Interaction, button):
        fight = FIGHTS.get(self.key)
        c = combat.find(fight, self.name) if fight else None
        if not c:
            return await i.response.send_message("They're not in the fight anymore.", ephemeral=True)
        if not (is_gm(i) or c["uid"] == i.user.id):
            return await i.response.send_message("Only that player or the GM can roll this.", ephemeral=True)
        combat.snapshot(fight)
        r = combat.death_save(c)
        save_fights()
        if r["ok"]:
            txt = f"1d10 [{r['roll']}] + {r['penalty']} = **{r['total']}** vs BODY {r['body']}\n✅ **{c['name']} hangs on.** Penalty is now +{c['penalty']}."
        else:
            why = "a natural 10" if r["roll"] == 10 else f"not under BODY {r['body']}"
            txt = f"1d10 [{r['roll']}] + {r['penalty']} = **{r['total']}** ({why})\n☠️ **{c['name']} is DEAD.**"
        log(fight, f"Death Save: {c['name']} {'lives' if r['ok'] else 'DIES'}")
        button.disabled = True
        e = discord.Embed(title=f"▓▒░ DEATH SAVE // {c['name']} ░▒▓", description=txt,
                          color=CYAN if r["ok"] else DARK_RED)
        e.set_footer(text=f"{FOOTER} // Core p.188")
        await i.response.edit_message(embed=e, view=self)
        await refresh(i.channel, self.key)


async def name_auto(i: discord.Interaction, current: str):
    fight = fight_of(i)
    if not fight:
        return []
    return [app_commands.Choice(name=c["name"], value=c["name"])
            for c in fight["combatants"] if current.lower() in c["name"].lower()][:25]


init = app_commands.Group(name="init", description="Initiative & combat tracker")


async def gm_only(i: discord.Interaction) -> bool:
    if is_gm(i):
        return True
    await i.response.send_message(f"Only the GM ({GM_ROLE}) can do that.", ephemeral=True)
    return False


async def need_fight(i: discord.Interaction):
    fight = fight_of(i)
    if not fight:
        await i.response.send_message("No fight in this channel. GM: `/init start`.", ephemeral=True)
    return fight


@init.command(name="start", description="GM: start a fight in this channel")
async def init_start(i: discord.Interaction):
    if not await gm_only(i):
        return
    if fight_of(i):
        return await i.response.send_message("A fight is already running here. `/init end` first.", ephemeral=True)
    FIGHTS[str(i.channel_id)] = combat.new_fight()
    save_fights()
    await i.response.send_message("⚔️ **Fight started!** Players: `/init join`. GM: `/init add` for NPCs, then `/init next`.")
    await refresh(i.channel, str(i.channel_id))


@init.command(name="join", description="Roll Initiative (REF + 1d10) and join the fight")
@app_commands.describe(ref="REF (auto from linked sheet)", hp="Max HP (auto)", sp_head="Head SP (auto)",
                       sp_body="Body SP (auto)", body="BODY for Death Saves (auto)", name="Name (auto)",
                       player="GM only: add this player instead of yourself")
async def init_join(i: discord.Interaction, ref: int | None = None, hp: int | None = None,
                    sp_head: int | None = None, sp_body: int | None = None, body: int | None = None,
                    name: str | None = None, player: discord.Member | None = None):
    fight = await need_fight(i)
    if not fight:
        return
    if player and player.id != i.user.id and not is_gm(i):
        return await i.response.send_message(f"Only the GM ({GM_ROLE}) can add another player.", ephemeral=True)
    who = player or i.user
    if any(c["uid"] == who.id for c in fight["combatants"]):
        return await i.response.send_message(f"{who.display_name} is already in this fight.", ephemeral=True)
    await i.response.defer(ephemeral=True)
    cs, penalty, cur_hp = {}, 0, None
    sid = sheets.get_link(who.id) if SHEETS_ON else None
    if sid:
        try:
            ch = await sheets.read(sid)
            cs = ch["combat"]
            name = name or ch["name"]
            penalty = cs.get("penalty") or 0
        except Exception:
            pass
    ref_given = ref
    ref = ref if ref is not None else cs.get("init")
    hp = hp if hp is not None else cs.get("max_hp")
    sp_head = sp_head if sp_head is not None else cs.get("sp_head")
    sp_body = sp_body if sp_body is not None else cs.get("sp_body")
    body = body if body is not None else cs.get("body")
    missing = [k for k, v in (("ref", ref), ("hp", hp), ("sp_head", sp_head), ("sp_body", sp_body), ("body", body)) if v is None]
    if missing:
        return await i.followup.send("Missing: " + ", ".join(f"`{m}`" for m in missing) +
                                     ". Add them to the command (or link your sheet with `/link`).", ephemeral=True)
    c = combat.make(combat.unique_name(fight, name or who.display_name), ref, hp, sp_head, sp_body, body,
                    uid=who.id, base_penalty=penalty)
    # REF for dodging: typed ref wins, else sheet REF Now (init bonus may include mods)
    c["ref_stat"] = ref_given if ref_given is not None else (cs.get("ref") if cs.get("ref") is not None else ref)
    if sid and cs.get("hp") is not None and cs["hp"] != hp:
        c["hp"] = cs["hp"]  # start at current HP from the sheet
    combat.snapshot(fight)
    combat.add(fight, c)
    log(fight, f"{c['name']} joined: {ref} + 1d10 [{c['roll']}] = {c['init']}")
    save_fights()
    await i.followup.send(f"🎲 Initiative: {ref} + 1d10 [{c['roll']}] = **{c['init']}**", ephemeral=True)
    await i.channel.send(f"⚡ **{c['name']}** joins the fight (Initiative **{c['init']}**).")
    await refresh(i.channel, str(i.channel_id))


def group_names(fight: dict) -> list:
    return list(dict.fromkeys(c["group"] for c in fight["combatants"] if c.get("group")))


async def group_auto(i: discord.Interaction, current: str):
    fight = fight_of(i)
    if not fight:
        return []
    return [app_commands.Choice(name=g, value=g) for g in group_names(fight) if current.lower() in g.lower()][:25]


@init.command(name="add", description="GM: add NPCs (rolls their Initiative)")
@app_commands.autocomplete(join_group=group_auto)
@app_commands.describe(name="e.g. Bozo", ref="REF", hp="Max HP", sp_head="Head SP", sp_body="Body SP",
                       body="BODY (Death Saves)", count="How many (numbered automatically)",
                       side="Enemy (red) or Ally (cyan). HP stays hidden either way",
                       group="Share ONE Initiative roll and ONE turn (e.g. a squad of 4)",
                       join_group="Add to an existing group: own stats, shares its Initiative + turn (e.g. a lieutenant)")
@app_commands.choices(side=[app_commands.Choice(name="Enemy", value="enemy"),
                            app_commands.Choice(name="Ally", value="ally")])
async def init_add(i: discord.Interaction, name: str, ref: int, hp: int, sp_head: int = 0, sp_body: int = 0,
                   body: int = 4, count: app_commands.Range[int, 1, 20] = 1,
                   side: str = "enemy", group: bool = False, join_group: str | None = None):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    mates = []
    if join_group:
        mates = next((combat.group_members(fight, g) for g in group_names(fight)
                      if g.lower() == join_group.strip().lower()), [])
        if not mates:
            return await i.response.send_message(f"No group `{join_group}` in the fight.", ephemeral=True)
    combat.snapshot(fight)
    added = []
    if mates:  # joins the group's Initiative slot and side; keeps its own stats
        gname = mates[0]["group"]
        for n in range(count):
            nm = combat.unique_name(fight, f"{name} {n + 1}" if count > 1 else name)
            c = combat.make(nm, ref, hp, sp_head, sp_body, body, npc=True, init_roll=mates[0]["roll"])
            c["ally"] = mates[0].get("ally", False)
            c["group"] = gname
            combat.add(fight, c)
            added.append(nm)
        added = [", ".join(added) + f" to group {gname} ({mates[0]['init']})"]
        log(fight, "Added " + ", ".join(added))
        save_fights()
        await i.response.send_message("Added: " + ", ".join(added), ephemeral=True)
        return await refresh(i.channel, str(i.channel_id))
    gname = combat.unique_group(fight, name) if group else None
    roll = combat.d(10) if group else None  # a group shares one Initiative roll
    for n in range(count):
        base = f"{gname}{n + 1}" if gname and gname != name else (f"{name} {n + 1}" if count > 1 else name)
        nm = combat.unique_name(fight, base)
        c = combat.make(nm, ref, hp, sp_head, sp_body, body, npc=True, init_roll=roll)
        c["ally"] = side == "ally"
        if gname:
            c["group"] = gname
        combat.add(fight, c)
        added.append(f"{nm} ({c['init']})")
    if gname:
        added = [f"group {gname} ×{count} ({ref + roll}): " + ", ".join(a.rsplit(" (", 1)[0] for a in added)]
    log(fight, "Added " + ", ".join(added))
    save_fights()
    await i.response.send_message("Added: " + ", ".join(added), ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="next", description="End the current turn (GM, or the player whose turn it is)")
async def init_next(i: discord.Interaction):
    fight = await need_fight(i)
    if not fight:
        return
    cs = fight["combatants"]
    holder = cs[fight["turn"]] if 0 <= fight["turn"] < len(cs) else None
    if not is_gm(i) and not (holder and holder["uid"] == i.user.id):
        return await i.response.send_message("Only the GM, or the player whose turn it is, can end the turn.",
                                             ephemeral=True)
    combat.snapshot(fight)
    c = combat.next_turn(fight)
    save_fights()
    if not c:
        return await i.response.send_message("No one left standing in the queue.", ephemeral=True)
    if c["uid"]:
        who = f"<@{c['uid']}>"
    else:
        who = f"{i.user.mention} (GM) **{unit_name(c)}**"  # NPC turn: ping the GM
    reap_dead(fight)
    save_fights()
    if c["npc"]:
        who = f"<@{i.user.id}> (GM) **{unit_name(c)}**" if is_gm(i) else f"(GM) **{unit_name(c)}**"
    await i.response.send_message(f"▶️ Round {fight['round']}: {who}, you're up!" + ("" if not c["uid"] else f" ({c['name']})") + "\n" + tracker_text(fight))
    unit = combat.group_members(fight, c["group"]) if c.get("group") else [c]
    for m in unit:  # every Mortally Wounded member of the unit rolls a Death Save
        if m["hp"] < 1 and not m["dead"]:
            e = discord.Embed(title=f"▓▒░ DEATH SAVE // {m['name']} ░▒▓", color=DARK_RED,
                              description=f"Mortally Wounded. Roll 1d10 + {m['penalty']}; must be under BODY {m['body']}. A 10 always fails.")
            await i.channel.send(embed=e, view=DeathSaveView(str(i.channel_id), m["name"]))
    await refresh(i.channel, str(i.channel_id))


@init.command(name="hit", description="GM: apply damage by hand")
@app_commands.describe(name="Target", damage="Damage rolled", location="Body or Head",
                       half_armor="Melee / Martial Arts (ignore half armor)", bypass_armor="Poison, fire, etc.")
@app_commands.choices(location=TARGETS)
@app_commands.autocomplete(name=name_auto)
async def init_hit(i: discord.Interaction, name: str, damage: int, location: app_commands.Choice[str] | None = None,
                   half_armor: bool = False, bypass_armor: bool = False):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    if bypass_armor:
        combat.snapshot(fight)
        c["hp"] -= damage
        state, _ = combat.wound(c)
        text = f"**{c['name']}** takes {damage} (ignores armor) → **{state}**"
        log(fight, text)
        save_fights()
        await refresh(i.channel, str(i.channel_id))
        return await i.response.send_message(text, ephemeral=True)
    text = await apply_attack(i.channel, str(i.channel_id),
                              {"target": c["name"], "dmg": damage, "loc": location.value if location else "body",
                               "half": half_armor, "crit": None})
    await i.response.send_message(text, ephemeral=True)


@init.command(name="heal", description="GM: heal HP")
@app_commands.autocomplete(name=name_auto)
async def init_heal(i: discord.Interaction, name: str, amount: int):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    combat.snapshot(fight)
    combat.heal(c, amount)
    log(fight, f"{c['name']} healed {amount}")
    save_fights()
    await i.response.send_message(f"💉 {c['name']} healed {amount}.", ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="set", description="GM: fix stats by hand")
@app_commands.describe(name="Who", hp="Current HP", max_hp="Max HP", sp_head="Head SP", sp_body="Body SP",
                       penalty="Death Save penalty", init_value="Initiative total (re-sorts)", dead="Mark dead/alive",
                       can_dodge="Dodge bullets: Yes (e.g. Reflex Co-Processor), No, or Auto (REF 8+)")
@app_commands.choices(can_dodge=[app_commands.Choice(name="Yes", value="yes"), app_commands.Choice(name="No", value="no"),
                                 app_commands.Choice(name="Auto (REF 8+)", value="auto")])
@app_commands.autocomplete(name=name_auto)
async def init_set(i: discord.Interaction, name: str, hp: int | None = None, max_hp: int | None = None,
                   sp_head: int | None = None, sp_body: int | None = None, penalty: int | None = None,
                   init_value: int | None = None, dead: bool | None = None,
                   can_dodge: app_commands.Choice[str] | None = None):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    combat.snapshot(fight)
    for k, v in (("hp", hp), ("max_hp", max_hp), ("sp_head", sp_head), ("sp_body", sp_body),
                 ("penalty", penalty), ("dead", dead)):
        if v is not None:
            c[k] = v
    if can_dodge:
        c["dodge"] = {"yes": True, "no": False}.get(can_dodge.value)
    if init_value is not None:
        cur = fight["combatants"][fight["turn"]] if fight["turn"] >= 0 else None
        for m in (combat.group_members(fight, c["group"]) if c.get("group") else [c]):
            m["init"], m["tb"] = init_value, []
        combat.resort(fight)
        if cur:
            fight["turn"] = fight["combatants"].index(cur)
    log(fight, f"GM edited {c['name']}")
    save_fights()
    await i.response.send_message(f"✏️ {c['name']} updated.", ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="crit", description="GM: add or clear a Critical Injury on someone")
@app_commands.describe(name="Who", injury="Injury name (leave empty + clear=True to remove all)",
                       roll="Roll it on the table instead", location="For rolling", clear="Remove all their crits")
@app_commands.choices(location=TARGETS)
@app_commands.autocomplete(name=name_auto)
async def init_crit(i: discord.Interaction, name: str, injury: str | None = None, roll: bool = False,
                    location: app_commands.Choice[str] | None = None, clear: bool = False):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    combat.snapshot(fight)
    if clear:
        c["crits"] = []
        msg = f"Cleared {c['name']}'s Critical Injuries."
    elif roll:
        cr = dice.crit(location.value if location else "body")
        combat.add_crit(c, cr)
        c["hp"] -= 5
        msg = f"☠️ {c['name']}: **{cr['name']}** (+5 Bonus Damage). {cr['effect']}"
    elif injury:
        c["crits"].append(injury)
        msg = f"Added {injury} to {c['name']}."
    else:
        return await i.response.send_message("Give `injury`, `roll:True` or `clear:True`.", ephemeral=True)
    log(fight, msg[:200])
    save_fights()
    await i.response.send_message(msg, ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="undo", description="GM: undo the last change")
async def init_undo(i: discord.Interaction):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    ok = combat.undo(fight)
    save_fights()
    await i.response.send_message("↩️ Undone." if ok else "Nothing to undo.", ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="remove", description="GM: remove someone (or their whole group) from the fight")
@app_commands.describe(whole_group="Remove everyone in this combatant's group (e.g. the squad drives off)")
@app_commands.autocomplete(name=name_auto)
async def init_remove(i: discord.Interaction, name: str, whole_group: bool = False):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    gone = combat.group_members(fight, c["group"]) if whole_group and c.get("group") else [c]
    combat.snapshot(fight)
    for x in gone:
        combat.remove(fight, x)
    names = ", ".join(x["name"] for x in gone)
    what = f"group {c['group']} ({names})" if len(gone) > 1 or (whole_group and c.get("group")) else c["name"]
    log(fight, f"{what} left the fight")
    save_fights()
    note = "" if not whole_group or c.get("group") else f" ({c['name']} isn't in a group.)"
    await i.response.send_message(f"Removed {what}.{note}", ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


@init.command(name="gm", description="GM: see everyone's real stats (only you see it)")
@app_commands.describe(name="Just this combatant (and their whole group, with full rows)")
@app_commands.autocomplete(name=name_auto)
async def init_gm(i: discord.Interaction, name: str | None = None):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    if not name:
        return await i.response.send_message(tracker_text(fight, gm=True), ephemeral=True)
    c = combat.find(fight, name)
    if not c:
        return await i.response.send_message(f"No `{name}` in the fight.", ephemeral=True)
    only = combat.group_members(fight, c["group"]) if c.get("group") else [c]
    extra = "".join(f"\n**{m['name']}**: BODY {m['body']}, REF {m.get('ref_stat', m['ref'])}"
                    + (f", {combat.wound(m)[1]}" if combat.wound(m)[1] else "") for m in only)
    await i.response.send_message((tracker_text(fight, gm=True, only=only) + extra)[:1990], ephemeral=True)


@init.command(name="show", description="Re-post the tracker at the bottom of the chat")
async def init_show(i: discord.Interaction):
    fight = await need_fight(i)
    if not fight:
        return
    if fight.get("msg_id"):
        try:
            await i.channel.get_partial_message(fight["msg_id"]).unpin()
        except discord.HTTPException:
            pass
    fight["msg_id"] = None
    await i.response.send_message("📋 Tracker re-posted.", ephemeral=True)
    await refresh(i.channel, str(i.channel_id))


class EndFightView(discord.ui.View):
    def __init__(self, key: str):
        super().__init__(timeout=120)
        self.key = key

    @discord.ui.button(label="End the fight", emoji="🏁", style=discord.ButtonStyle.danger)
    async def yes(self, i: discord.Interaction, button):
        if not await gm_only(i):
            return
        fight = FIGHTS.get(self.key)
        if not fight:
            return await i.response.edit_message(content="No fight here anymore.", view=None)
        final = tracker_text(fight)  # public view: NPC HP stays hidden
        if fight.get("msg_id"):
            try:
                await i.channel.get_partial_message(fight["msg_id"]).unpin()
            except discord.HTTPException:
                pass
        FIGHTS["ended:" + self.key] = FIGHTS.pop(self.key)  # last state kept for /init restore
        save_fights()
        await i.response.edit_message(content="Ended. Mistake? `/init restore` brings it back exactly as it was.",
                                      view=None)
        await i.channel.send(f"🏁 **Fight over after {fight['round']} rounds.**\n" + final)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def no(self, i: discord.Interaction, button):
        await i.response.edit_message(content="Kept going. The fight is still on.", view=None)


@init.command(name="end", description="GM: end the fight (asks to confirm; /init restore undoes it)")
async def init_end(i: discord.Interaction):
    if not await gm_only(i):
        return
    fight = await need_fight(i)
    if not fight:
        return
    await i.response.send_message(f"End the fight after {fight['round']} rounds?",
                                  view=EndFightView(str(i.channel_id)), ephemeral=True)


@init.command(name="restore", description="GM: bring back the last fight ended in this channel")
async def init_restore(i: discord.Interaction):
    if not await gm_only(i):
        return
    key = str(i.channel_id)
    if key in FIGHTS:
        return await i.response.send_message("A fight is running here. `/init end` it first.", ephemeral=True)
    old = FIGHTS.pop("ended:" + key, None)
    if not old:
        return await i.response.send_message("No ended fight to restore in this channel.", ephemeral=True)
    old["msg_id"] = None
    FIGHTS[key] = old
    log(old, "GM restored the fight")
    save_fights()
    await i.response.send_message(f"♻️ Fight restored (round {old['round']}).", ephemeral=True)
    await refresh(i.channel, key)


bot.tree.add_command(init)


# ---------- /net: NET Architecture map (image) ----------
NETS = netmap.load_all()
WHAT = [app_commands.Choice(name=n, value=v) for n, v in (
    ("File", "file"), ("Password", "password"), ("Control Node", "node"), ("Black ICE", "ice"),
    ("Demon", "demon"), ("Empty", "empty"))]
net = app_commands.Group(name="net", description="NET Architecture map (GM)")


def save_nets():
    netmap.save_all(NETS)


async def map_message(n: dict, gm: bool = False, note: str = ""):
    buf = await asyncio.to_thread(netmap.render, n, gm)
    f = discord.File(buf, filename="netmap.png")
    e = discord.Embed(color=RED if not gm else discord.Color.from_rgb(200, 60, 255), description=note or None)
    e.set_image(url="attachment://netmap.png")
    e.set_footer(text=FOOTER + " // NET")
    return e, f


async def net_refresh(channel, key: str, repost: bool = False, note: str = ""):
    """Update the pinned public map in place, or (repost) post a fresh one at the bottom of the chat,
    delete the old one and pin the new one (house rule: re-show the map on every reveal/move/status)."""
    n = NETS.get(key)
    if not n or channel is None:
        return
    e, f = await map_message(n, note=note)
    if n.get("msg_id") and not repost:
        try:
            await channel.get_partial_message(n["msg_id"]).edit(embed=e, attachments=[f])
            return
        except discord.HTTPException:
            e, f = await map_message(n)
    if n.get("msg_id") and repost:
        try:
            await channel.get_partial_message(n["msg_id"]).delete()
        except discord.HTTPException:
            pass
    msg = await channel.send(embed=e, file=f)
    n["msg_id"] = msg.id
    save_nets()
    await try_pin(channel, msg)


async def need_net(i: discord.Interaction):
    n = NETS.get(str(i.channel_id))
    if not n:
        await i.response.send_message("No NET map in this channel. GM: `/net new`.", ephemeral=True)
    return n


async def net_floor(i: discord.Interaction, n: dict, floor: str):
    fid = netmap.norm_fid(floor)
    if fid not in n["floors"]:
        await i.response.send_message(f"No floor `{floor}` on this map (e.g. `5` or `5b`).", ephemeral=True)
        return None
    return fid


async def net_done(i: discord.Interaction, text: str, note: str = ""):
    """note = public caption; a note re-posts the map at the bottom of the chat."""
    await i.response.send_message(text, ephemeral=True)
    await net_refresh(i.channel, str(i.channel_id), repost=bool(note), note=note)


@net.command(name="new", description="GM: start a NET map in this channel")
@app_commands.describe(name="e.g. Arasaka Subnet", difficulty="Sets Password/File/Node DVs (Core p.210)",
                       runner="The Netrunner (player)", runner_name="Runner name if not a player (or to override)",
                       random="Build it from the Core tables (3d6 floors, branches, Lobby + Body)",
                       floors="Blank floors to fill yourself with /net set (if not random)",
                       size="Random map size (house rules): Tiny 2, Small 3-4, Medium 5-8, Large 7-18 floors",
                       goal="Random map: what the bottom floor is (empty = Core roll; Tiny = Control Node)",
                       goal_name="Label for the goal, e.g. Vault Door or Payroll")
@app_commands.choices(difficulty=[app_commands.Choice(name=f"{d} (DV{netmap.DIFF_DV[d]})", value=d)
                                  for d in netmap.DIFFICULTIES],
                      size=[app_commands.Choice(name=n, value=n) for n in netmap.SIZES],
                      goal=[app_commands.Choice(name="Control Node", value="node"),
                            app_commands.Choice(name="File", value="file")])
async def net_new(i: discord.Interaction, name: str, difficulty: app_commands.Choice[str] | None = None,
                  runner: discord.Member | None = None, runner_name: str | None = None,
                  random: bool = False, floors: app_commands.Range[int, 1, 30] = 6,
                  size: app_commands.Choice[str] | None = None, goal: app_commands.Choice[str] | None = None,
                  goal_name: str = ""):
    if not await gm_only(i):
        return
    key = str(i.channel_id)
    if key in NETS:
        return await i.response.send_message("There's already a NET map here. `/net end` it first.", ephemeral=True)
    if difficulty is None and not (size and size.value == "Tiny"):
        return await i.response.send_message("Pick a `difficulty` (only Tiny defaults to Basic).", ephemeral=True)
    diff = difficulty.value if difficulty else "Basic"
    rname = runner_name or (runner.display_name if runner else "Runner")
    n = netmap.new_net(name, diff, rname, runner.id if runner else None)
    if random or size:
        total, nb = netmap.generate(n, size.value if size else None, goal.value if goal else None, goal_name)
        loops = sum(1 for b in n["branches"] if b.get("to"))
        info = (f"{size.value}: **{total}** floors deep, **{nb}** branch(es) ({loops} loop back)." if size
                else f"Rolled **{total}** floors, **{nb}** branch(es) from the Core tables.")
    else:
        netmap.add_main(n, floors)
        info = f"**{floors}** blank floors. Fill them with `/net set`."
    NETS[key] = n
    save_nets()
    await i.response.send_message(f"🕸️ NET map **{name}** ready. {info} Check it with `/net gm`.", ephemeral=True)
    await net_refresh(i.channel, key)


@net.command(name="set", description="GM: set what's on a floor")
@app_commands.describe(floor="Floor, e.g. 5 or 5b", what="What's behind the door",
                       name="ICE e.g. 'Hellhound x2, Killer'; Demon e.g. Imp; Node/File label e.g. Cameras",
                       dv="DV (Password/File/Control Node)", rez="REZ for custom ICE/Demon")
@app_commands.choices(what=WHAT)
async def net_set(i: discord.Interaction, floor: str, what: app_commands.Choice[str],
                  name: str = "", dv: int | None = None, rez: int | None = None):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    fid = await net_floor(i, n, floor)
    if not fid:
        return
    fl = n["floors"][fid]
    fl.update({"kind": what.value, "name": "", "dv": None, "ice": [], "status": ""})
    if what.value in ("ice", "demon"):
        fl["ice"] = netmap.parse_ice(name or ("Black ICE" if what.value == "ice" else "Demon"), rez)
        fl["name"] = name if what.value == "demon" else ""
    else:
        fl["name"] = name
        fl["dv"] = dv if dv is not None else (netmap.DIFF_DV[n["difficulty"]] if what.value in ("file", "password", "node") else None)
    save_nets()
    await net_done(i, f"Floor {fid}: {what.name}" + (f" {name}" if name else "") + (f" DV{fl['dv']}" if fl["dv"] else ""))


@net.command(name="branch", description="GM: add a branch splitting off below a floor")
@app_commands.describe(from_floor="Main floor it splits from (2 or deeper, Core p.210)", floors="How many floors",
                       loop="House rule: the branch's last floor links back into the main floor at the same depth")
@app_commands.rename(from_floor="from")
async def net_branch(i: discord.Interaction, from_floor: int, floors: app_commands.Range[int, 1, 15],
                     loop: bool = False):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    if not 2 <= from_floor <= n["main"]:
        return await i.response.send_message(
            f"Branches split off after floor 2 (Core p.210). Pick 2 to {n['main']}.", ephemeral=True)
    if loop and from_floor + floors > n["main"]:
        return await i.response.send_message(
            f"A loop links back into the main floor at the same depth, so the branch can't go past floor {n['main']}.",
            ephemeral=True)
    rejoin = from_floor + floors if loop else None
    letter = netmap.add_branch(n, from_floor, floors, rejoin)
    warn = f" Loops back into floor {rejoin}." if rejoin else ""
    if not loop and from_floor + floors >= n["main"]:
        warn += " ⚠️ It's as deep as the main shaft: the main shaft should be the longest (it holds the bottom)."
    save_nets()
    await net_done(i, f"Branch **{letter}**: floors {from_floor + 1}{letter}–{from_floor + floors}{letter} "
                      f"(blank, fill with `/net set`).{warn}")


@net.command(name="reveal", description="GM: reveal floors from the top down to a floor")
@app_commands.describe(to="Deepest floor to reveal, e.g. 5 or 6b",
                       mode="Pathfinder = type only (no DVs); Explore = everything")
@app_commands.choices(mode=[app_commands.Choice(name="Pathfinder (type only)", value="pf"),
                            app_commands.Choice(name="Explore (full)", value="explored")])
async def net_reveal(i: discord.Interaction, to: str, mode: app_commands.Choice[str]):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    fid = await net_floor(i, n, to)
    if not fid:
        return
    rank = netmap.STATES.index
    for f in netmap.path_to(n, fid):
        fl = n["floors"][f]
        if rank(fl["state"]) < rank(mode.value):
            fl["state"] = mode.value
    save_nets()
    await net_done(i, f"Revealed down to {fid} ({mode.name}).",
                   "🛰️ **Pathfinder** maps new floors." if mode.value == "pf" else "🛰️ New floors revealed.")


@net.command(name="move", description="GM: move the runner to a floor (it counts as explored)")
@app_commands.describe(floor="e.g. 3 or 5b")
async def net_move(i: discord.Interaction, floor: str):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    fid = await net_floor(i, n, floor)
    if not fid:
        return
    n["pos"] = fid
    n["floors"][fid]["state"] = "explored"
    save_nets()
    await net_done(i, f"{n['runner']} is on floor {fid}.", f"▶ **{n['runner']}** moves to floor **{fid}**.")


@net.command(name="status", description="GM: tag a floor (OPEN, COPIED...) or update ICE REZ")
@app_commands.describe(floor="e.g. 2 or 5b", text="Tag like OPEN, COPIED, CONTROLLED, DEREZZED (empty clears)",
                       rez="New REZ for the ICE/Demon", ice="Which ICE on the floor (1-4), default 1")
async def net_status(i: discord.Interaction, floor: str, text: str | None = None, rez: int | None = None,
                     ice: app_commands.Range[int, 1, 4] = 1):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    fid = await net_floor(i, n, floor)
    if not fid:
        return
    fl = n["floors"][fid]
    out = []
    if rez is not None:
        if ice > len(fl["ice"]):
            return await i.response.send_message("No ICE with that number on this floor.", ephemeral=True)
        fl["ice"][ice - 1]["rez"] = max(0, rez)
        out.append(f"{fl['ice'][ice - 1]['name']} REZ {max(0, rez)}")
        if fl["ice"] and all(x["rez"] <= 0 for x in fl["ice"]) and text is None:
            fl["status"] = "DEREZZED"
            out.append("all ICE derezzed")
    if text is not None:
        fl["status"] = text.strip()[:16]
        out.append(f"tag '{fl['status']}'" if fl["status"] else "tag cleared")
    if not out:
        return await i.response.send_message("Give `text` and/or `rez`.", ephemeral=True)
    save_nets()
    await net_done(i, f"Floor {fid}: " + ", ".join(out), f"⚡ Floor **{fid}** updated." if n["floors"][fid]["state"] != "hidden" else "")


@net.command(name="gm", description="GM: see the full map with every floor and DV (only you)")
async def net_gm(i: discord.Interaction):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    await i.response.defer(ephemeral=True)
    e, f = await map_message(n, gm=True)
    await i.followup.send(embed=e, file=f, ephemeral=True)


@net.command(name="show", description="Re-post the NET map at the bottom of the chat")
async def net_show(i: discord.Interaction):
    n = await need_net(i)
    if not n:
        return
    await i.response.send_message("🕸️ Map re-posted.", ephemeral=True)
    await net_refresh(i.channel, str(i.channel_id), repost=True)


@net.command(name="end", description="GM: close the NET map")
async def net_end(i: discord.Interaction):
    if not await gm_only(i):
        return
    n = await need_net(i)
    if not n:
        return
    if n.get("msg_id"):
        try:
            await i.channel.get_partial_message(n["msg_id"]).unpin()
        except discord.HTTPException:
            pass
    del NETS[str(i.channel_id)]
    save_nets()
    await i.response.send_message(f"🔌 **{n['name']}**: run over, map closed.")


bot.tree.add_command(net)


# ---------- LUCK tracker (GM) ----------
LUCK = luck_db.load_all()
luck = app_commands.Group(name="luck", description="LUCK tracker (GM)")


def save_luck():
    luck_db.save_all(LUCK)


def luck_embed(t: dict) -> discord.Embed:
    rows = [f"`{p['name'][:14]:<14}` {luck_db.bar(p['cur'], p['max'])} **{p['cur']}/{p['max']}**"
            for p in t["players"]] or ["*No players yet. `/luck add name max`*"]
    e = discord.Embed(title=f"🍀 LUCK TRACKER // SESSION {t['session']}", color=YELLOW, description="\n".join(rows))
    rec = luck_db.recent(t)
    e.add_field(name="Recent (this session)", value="\n".join(luck_db.line(x) for x in rec) or "*Nothing spent yet.*",
                inline=False)
    e.set_footer(text=f"{FOOTER} // LUCK refills each session (Core p.70) // /luck log for full history")
    return e


class LuckView(discord.ui.View):
    """Pinned panel: one button per player + Undo + New session. Custom ids survive restarts."""

    def __init__(self, key: str):
        super().__init__(timeout=None)
        self.key = key
        t = LUCK.get(key) or luck_db.new_tracker()
        for n, p in enumerate(t["players"]):
            b = discord.ui.Button(label=f"{p['name'][:20]} ({p['cur']})", emoji="🍀", row=n // 3,
                                  style=discord.ButtonStyle.primary if p["cur"] else discord.ButtonStyle.secondary,
                                  custom_id=f"luck:{key}:p:{p['name'][:60]}")
            b.callback = self._spend_cb(p["name"])
            self.add_item(b)
        u = discord.ui.Button(label="Undo", emoji="↩", row=2, style=discord.ButtonStyle.secondary,
                              custom_id=f"luck:{key}:undo")
        u.callback = self.undo
        s = discord.ui.Button(label="New session", emoji="🔄", row=2, style=discord.ButtonStyle.success,
                              custom_id=f"luck:{key}:new")
        s.callback = self.new
        self.add_item(u)
        self.add_item(s)

    def _spend_cb(self, name: str):
        async def cb(i: discord.Interaction):
            if not await gm_only(i):
                return
            t = LUCK.get(self.key)
            p = luck_db.find(t, name) if t else None
            if not p:
                return await i.response.send_message("That player isn't on the tracker anymore.", ephemeral=True)
            if p["cur"] < 1:
                return await i.response.send_message(f"**{p['name']}** has no LUCK left this session.", ephemeral=True)
            await i.response.send_message(f"**{p['name']}** has {p['cur']}/{p['max']} LUCK. How is it used?",
                                          view=LuckModeView(self.key, p["name"]), ephemeral=True)
        return cb

    async def undo(self, i: discord.Interaction):
        if not await gm_only(i):
            return
        t = LUCK.get(self.key)
        e = luck_db.undo(t) if t else None
        if not e:
            return await i.response.send_message("Nothing to undo this session.", ephemeral=True)
        save_luck()
        await i.response.send_message(f"↩ Undone: {luck_db.line(e)}", ephemeral=True)
        await luck_refresh(i.channel, self.key)

    async def new(self, i: discord.Interaction):
        if not await gm_only(i):
            return
        t = LUCK.get(self.key)
        if not t:
            return await i.response.send_message("No tracker here.", ephemeral=True)
        luck_db.new_session(t)
        save_luck()
        await i.response.send_message(f"🔄 Session {t['session']} started. Everyone is back to max LUCK.",
                                      ephemeral=True)
        await luck_refresh(i.channel, self.key)


class LuckModeView(discord.ui.View):
    def __init__(self, key: str, name: str):
        super().__init__(timeout=300)
        self.key, self.name = key, name

    @discord.ui.button(label="+2 before roll", emoji="➕", style=discord.ButtonStyle.primary)
    async def before(self, i: discord.Interaction, button):
        await i.response.send_modal(LuckModal(self.key, self.name, "before"))

    @discord.ui.button(label="Reroll after", emoji="🔁", style=discord.ButtonStyle.primary)
    async def reroll(self, i: discord.Interaction, button):
        await i.response.send_modal(LuckModal(self.key, self.name, "reroll"))


class LuckModal(discord.ui.Modal):
    def __init__(self, key: str, name: str, mode: str):
        super().__init__(title=f"{name[:28]}: {luck_db.MODES[mode]}")
        self.key, self.name, self.mode = key, name, mode
        self.pts = discord.ui.TextInput(label="Points", default="1", max_length=2)
        self.why = discord.ui.TextInput(label="Used for", placeholder="e.g. Handgun shot at the Legion officer",
                                        max_length=200, required=False)
        self.add_item(self.pts)
        self.add_item(self.why)

    async def on_submit(self, i: discord.Interaction):
        t = LUCK.get(self.key)
        if not t:
            return await i.response.send_message("No tracker here anymore.", ephemeral=True)
        try:
            pts = int(str(self.pts.value).strip())
        except ValueError:
            return await i.response.send_message("Points must be a number.", ephemeral=True)
        ok, msg = luck_db.spend(t, self.name, pts, self.mode, str(self.why.value))
        if not ok:
            return await i.response.send_message(msg, ephemeral=True)
        save_luck()
        await i.response.send_message(f"🍀 {msg}", ephemeral=True)
        await luck_refresh(i.channel, self.key)


async def luck_refresh(channel, key: str, repost: bool = False):
    """Edit the pinned panel in place (buttons rebuilt), or post + pin a new one."""
    t = LUCK.get(key)
    if not t or channel is None:
        return
    view = LuckView(key)
    if t.get("msg_id") and not repost:
        try:
            await channel.get_partial_message(t["msg_id"]).edit(embed=luck_embed(t), view=view)
            bot.add_view(view, message_id=t["msg_id"])
            return
        except discord.HTTPException:
            pass
    if t.get("msg_id"):
        try:
            await channel.get_partial_message(t["msg_id"]).delete()
        except discord.HTTPException:
            pass
    msg = await channel.send(embed=luck_embed(t), view=view)
    t["msg_id"] = msg.id
    save_luck()
    bot.add_view(view, message_id=msg.id)
    await try_pin(channel, msg)


async def luck_name_auto(i: discord.Interaction, current: str):
    t = LUCK.get(str(i.channel_id))
    if not t:
        return []
    return [app_commands.Choice(name=p["name"], value=p["name"])
            for p in t["players"] if current.lower() in p["name"].lower()][:25]


@luck.command(name="add", description="GM: add a player to the LUCK tracker (or change their max)")
@app_commands.describe(name="Character or player name (free text)", max="Their LUCK STAT")
async def luck_add(i: discord.Interaction, name: str, max: app_commands.Range[int, 1, 10]):
    if not await gm_only(i):
        return
    key = str(i.channel_id)
    t = LUCK.setdefault(key, luck_db.new_tracker())
    msg = luck_db.add(t, name, max)
    save_luck()
    await i.response.send_message(msg, ephemeral=True)
    await luck_refresh(i.channel, key)


@luck.command(name="remove", description="GM: remove a player from the LUCK tracker (log is kept)")
@app_commands.autocomplete(name=luck_name_auto)
async def luck_remove(i: discord.Interaction, name: str):
    if not await gm_only(i):
        return
    key = str(i.channel_id)
    t = LUCK.get(key)
    if not t or not luck_db.remove(t, name):
        return await i.response.send_message(f"No `{name}` on this tracker.", ephemeral=True)
    save_luck()
    await i.response.send_message(f"Removed **{name}**. Their log entries are kept.", ephemeral=True)
    await luck_refresh(i.channel, key)


@luck.command(name="panel", description="GM: post (or re-post) the pinned LUCK panel here")
async def luck_panel(i: discord.Interaction):
    if not await gm_only(i):
        return
    key = str(i.channel_id)
    LUCK.setdefault(key, luck_db.new_tracker())
    save_luck()
    await i.response.send_message("🍀 LUCK panel posted.", ephemeral=True)
    await luck_refresh(i.channel, key, repost=True)


@luck.command(name="log", description="GM: full LUCK log, split by session (only you see it)")
@app_commands.describe(name="Only this player", session="Only this session number")
@app_commands.autocomplete(name=luck_name_auto)
async def luck_log(i: discord.Interaction, name: str | None = None,
                   session: app_commands.Range[int, 1, 999] | None = None):
    if not await gm_only(i):
        return
    t = LUCK.get(str(i.channel_id))
    text = luck_db.full_log(t, name, session) if t else ""
    if not text:
        return await i.response.send_message("No LUCK spent yet (for that filter).", ephemeral=True)
    if len(text) <= 1900:
        return await i.response.send_message(f"```\n{text}\n```", ephemeral=True)
    import io
    f = discord.File(io.BytesIO(text.encode()), filename="luck-log.txt")
    await i.response.send_message("Full LUCK log:", file=f, ephemeral=True)


bot.tree.add_command(luck)


async def at_auto(i: discord.Interaction, current: str):
    return await name_auto(i, current)


attack.autocomplete("at")(at_auto)


@bot.tree.command(name="help", description="How to use Fixer Bot")
async def help_cmd(i: discord.Interaction):
    e = discord.Embed(title="▓▒░ FIXER BOT // HOW TO ROLL ░▒▓", color=CYAN,
        description="Type `/` and pick a command. Discord shows a box for each input.")
    e.add_field(name="🔗 /link  ·  /sheet", value=(
        "Connect your character sheet once: share it with the bot (Viewer), then `/link` + the sheet's URL.\n"
        "`/sheet` shows who you're linked to."), inline=False)
    e.add_field(name="🖼️ /portrait", value=(
        "• **image**: upload a PNG/JPG of your character. It shows on your rolls.\n"
        "Run `/portrait` with no image to remove it."), inline=False)
    e.add_field(name="🎲 /check", value=(
        "• **skill**: pick from your sheet, e.g. `Handgun`. The bot adds your BASE + 1d10.\n"
        "• or **dice**: e.g. `1d10+12` (STAT 6 + Skill 6 = 12)\n"
        "• **mod**: extra +/-, **comment**: what it's for\n"
        "A natural 10 adds another d10; a natural 1 subtracts one."), inline=False)
    e.add_field(name="🎯 /dice", value=(
        "Plain dice, no special rules.\n"
        "• **dice**: e.g. `2d6+3` or `1d100`\n"
        "• **comment**: optional"), inline=False)
    e.add_field(name="🔫 /attack", value=(
        "• **target**: Body, or Head for an Aimed Shot\n"
        "• **weapon**: pick from your sheet (to hit + damage are filled in)\n"
        "• or **attack** `1d10+14` + **damage** `3d6` by hand\n"
        "Two or more 6s on damage rolls a Critical Injury automatically.\n"
        "Your GM tells you if you hit."), inline=False)
    e.add_field(name="💰 /hustle", value=(
        "A week of side work (needs 7 free days). Uses your Role + Rank from your sheet, "
        "or pick them. Add the eddies to your Ledger."), inline=False)
    e.add_field(name="⚔️ Combat: /init", value=(
        "• `/init join`: roll Initiative (REF + 1d10). Linked sheets fill in HP/SP/BODY; "
        "otherwise add `ref hp sp_head sp_body body`.\n"
        "• `/attack ... at:<name>`: target someone. The GM presses Hit/Miss and damage is applied for you.\n"
        "  `half_armor` for melee/Martial Arts, `autofire` + `dv` for SMGs/rifles.\n"
        "• `shots:2` = two separate attacks (ROF 2) in one roll.\n"
        "• REF 8+ (or GM `/init set can_dodge`) and hit? You get pinged: roll Evasion, press **Dodged** if it's equal or higher.\n"
        "• Mortally Wounded? A **Death Save** button appears on your turn.\n"
        "• Your turn done? `/init next` (you or the GM).\n• GM: `start add next hit heal set crit undo remove gm show end restore` (`join player:` adds a PC) (`add group:True` = squad, one turn; `add join_group:` = lieutenant with own stats in that squad; `remove whole_group:True`)"), inline=False)
    e.add_field(name="⭐ Role Abilities", value=(
        "Also on `/check skill:`. Pick the ⭐ entries: Interface, Charismatic Impact, Credibility, "
        "Backup, Haggle, Tech Expertise, Medtech. Ranks come from your sheet (or add `rank:`)."), inline=False)
    e.add_field(name="🕸️ /net", value="NET map for Netrunners. The GM builds and reveals it; `/net show` re-posts it.", inline=False)
    e.add_field(name="🍀 /luck", value="GM only: LUCK tracker panel. `add` players, press a name to log a spend, Undo, New session refill, `log` for history.", inline=False)
    e.add_field(name="☠️ /crit", value="Rolls a Critical Injury. Pick **Body** or **Head**.", inline=False)
    e.add_field(name="📻 /weather", value="Night City forecast. **season** is optional (random if empty).", inline=False)
    e.set_footer(text="Not sure what to roll? Ask your GM. // " + FOOTER)
    await i.response.send_message(embed=e, ephemeral=True)


bot.run(TOKEN)
