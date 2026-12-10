"""Fixer Bot: Cyberpunk RED Discord bot. Run: python bot.py (token in .env)."""
import os
import random
import re
import textwrap

import discord
from discord import app_commands
from dotenv import load_dotenv

import dice
import hustle as hustle_tbl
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
    if not ch:
        return []
    names = [disp for _, (disp, base) in ch["skills"].items() if current.lower() in disp.lower()]
    return [app_commands.Choice(name=f"{n} (+{ch['skills'][sheets.norm(n)][1]})", value=n) for n in names[:25]]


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


@bot.tree.command(name="check", description="Roll dice (1d10+12) or a skill from your linked sheet")
@app_commands.describe(dice_expr="Dice, e.g. 1d10+12 (leave empty if using skill)",
                       skill="Skill from your linked sheet, e.g. Handgun", mod="Extra modifier, e.g. -2",
                       comment="What it's for (optional)", player="GM only: roll from this player's sheet",
                       secret="Only you see the result")
@app_commands.rename(dice_expr="dice")
@app_commands.autocomplete(skill=skill_auto)
async def check(i: discord.Interaction, dice_expr: str | None = None, skill: str | None = None, mod: int = 0,
                comment: str = "", player: discord.Member | None = None, secret: bool = False):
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
    await send(i, e, ch, ephemeral=secret)


@bot.tree.command(name="dice", description="Plain dice roll, e.g. 2d6+3 (no explosions)")
@app_commands.describe(dice_expr="Dice, e.g. 2d6+3 or 1d100", comment="What it's for (optional)")
@app_commands.rename(dice_expr="dice")
async def plain_dice(i: discord.Interaction, dice_expr: str, comment: str = ""):
    r = dice.damage(dice_expr)  # plain sum, no exploding
    if not r:
        return await i.response.send_message(BAD.format(dice_expr), ephemeral=True)
    e = base_embed(i, header("DICE", comment), CYAN)
    e.description = big(r["total"]) + f"`{r['text']}`"
    await i.response.send_message(embed=e)


@bot.tree.command(name="attack", description="Attack + damage; rolls a Critical Injury on 2+ sixes")
@app_commands.describe(target="Body or Head (Aimed Shot)", weapon="Weapon from your linked sheet",
                       attack="Attack dice, e.g. 1d10+14 (if no weapon)", damage="Damage dice, e.g. 3d6 (if no weapon)",
                       mod="Extra attack modifier, e.g. -8 for Aimed Shot", comment="Weapon/target (optional)",
                       player="GM only: attack with this player's sheet")
@app_commands.choices(target=TARGETS)
@app_commands.autocomplete(weapon=weapon_auto)
async def attack(i: discord.Interaction, target: app_commands.Choice[str], weapon: str | None = None,
                 attack: str | None = None, damage: str | None = None, mod: int = 0, comment: str = "",
                 player: discord.Member | None = None):
    ch = None
    if weapon:
        ch, err = await character_for(i, player)
        if err:
            return await i.response.send_message(err, ephemeral=True)
        key = sheets.find([w for w, _, _ in ch["weapons"]], weapon)
        if not key:
            return await i.response.send_message(f"No weapon like `{weapon}` on {ch['name']}'s sheet.", ephemeral=True)
        wn, hit, dmg_expr = next(w for w in ch["weapons"] if w[0] == key)
        attack = attack or f"1d10+{hit}"
        damage = damage or dmg_expr
        comment = comment or wn
    if not attack or not damage:
        return await i.response.send_message("Give a `weapon` from your sheet, or both `attack` and `damage`.", ephemeral=True)
    if mod:
        attack += f"{mod:+d}"
    a = dice.roll(attack)
    dmg = dice.damage(damage)
    if not a or not dmg:
        return await i.response.send_message(BAD.format(attack if not a else damage), ephemeral=True)
    e = base_embed(i, header("ATTACK", comment), roll_color(a) if a["explode"] else RED)
    if ch:
        by_line(e, i, ch, player)
    e.add_field(name="🎯 TO HIT", value=big(a["total"]) + f"`{a['text']}`" + explode_line(a), inline=True)
    e.add_field(name=f"💥 DAMAGE ({target.name})", value=big(dmg["total"]) + f"`{dmg['text']}`", inline=True)
    if dmg["crit"]:
        e.add_field(name="\u200b", value=crit_table(dice.crit(target.value), target.name), inline=False)
    await send(i, e, ch)


# ---------- portraits ----------
PORTRAIT_DIR = "portraits"
IMG_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}


def portrait_path(sheet_id: str):
    for ext in IMG_TYPES.values():
        p = os.path.join(PORTRAIT_DIR, f"{sheet_id}.{ext}")
        if os.path.exists(p):
            return p
    return None


async def send(i: discord.Interaction, e: discord.Embed, ch=None, ephemeral: bool = False):
    """Send an embed, adding the character's portrait as a thumbnail if there is one."""
    path = portrait_path(ch["id"]) if ch else None
    if path:
        fname = "portrait" + os.path.splitext(path)[1]
        e.set_thumbnail(url=f"attachment://{fname}")
        return await i.response.send_message(embed=e, file=discord.File(path, filename=fname), ephemeral=ephemeral)
    await i.response.send_message(embed=e, ephemeral=ephemeral)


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
    e.add_field(name="☠️ /crit", value="Rolls a Critical Injury. Pick **Body** or **Head**.", inline=False)
    e.add_field(name="📻 /weather", value="Night City forecast. **season** is optional (random if empty).", inline=False)
    e.set_footer(text="Not sure what to roll? Ask your GM. // " + FOOTER)
    await i.response.send_message(embed=e, ephemeral=True)


bot.run(TOKEN)
