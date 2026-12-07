"""Fixer Bot: Cyberpunk RED Discord bot. Run: python bot.py (token in .env)."""
import os
import random
import re
import textwrap

import discord
from discord import app_commands
from dotenv import load_dotenv

import dice

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = os.environ.get("GUILD_ID")  # optional: instant command sync to one server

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


@bot.tree.command(name="check", description="Roll dice, e.g. 1d10+12")
@app_commands.describe(dice_expr="Dice, e.g. 1d10+12", comment="What it's for (optional)")
@app_commands.rename(dice_expr="dice")
async def check(i: discord.Interaction, dice_expr: str, comment: str = ""):
    r = dice.roll(dice_expr)
    if not r:
        return await i.response.send_message(BAD.format(dice_expr), ephemeral=True)
    e = base_embed(i, header("SKILL CHECK", comment), roll_color(r))
    e.description = big(r["total"]) + f"`{r['text']}`" + explode_line(r)
    await i.response.send_message(embed=e)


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
@app_commands.describe(attack="Attack dice, e.g. 1d10+14", damage="Damage dice, e.g. 3d6", target="Body or Head (Aimed Shot)", comment="Weapon/target (optional)")
@app_commands.choices(target=TARGETS)
async def attack(i: discord.Interaction, attack: str, damage: str, target: app_commands.Choice[str], comment: str = ""):
    a = dice.roll(attack)
    dmg = dice.damage(damage)
    if not a or not dmg:
        return await i.response.send_message(BAD.format(attack if not a else damage), ephemeral=True)
    e = base_embed(i, header("ATTACK", comment), roll_color(a) if a["explode"] else RED)
    e.add_field(name="🎯 TO HIT", value=big(a["total"]) + f"`{a['text']}`" + explode_line(a), inline=True)
    e.add_field(name=f"💥 DAMAGE ({target.name})", value=big(dmg["total"]) + f"`{dmg['text']}`", inline=True)
    if dmg["crit"]:
        e.add_field(name="​", value=crit_table(dice.crit(target.value), target.name), inline=False)
    await i.response.send_message(embed=e)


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
    e.add_field(name="🎲 /check", value=(
        "Any roll. Most checks are **1d10 + STAT + Skill**.\n"
        "• **dice**: e.g. `1d10+12` (STAT 6 + Skill 6 = 12)\n"
        "• **comment**: what it's for, e.g. `Stealth`\n"
        "A natural 10 adds another d10; a natural 1 subtracts one."), inline=False)
    e.add_field(name="🎯 /dice", value=(
        "Plain dice, no special rules.\n"
        "• **dice**: e.g. `2d6+3` or `1d100`\n"
        "• **comment**: optional"), inline=False)
    e.add_field(name="🔫 /attack", value=(
        "Attack and damage in one go.\n"
        "• **attack**: e.g. `1d10+14` (REF + weapon skill)\n"
        "• **damage**: your weapon's damage, e.g. `3d6`\n"
        "• **target**: Body, or Head for an Aimed Shot\n"
        "Two or more 6s on damage rolls a Critical Injury automatically.\n"
        "Your GM tells you if you hit."), inline=False)
    e.add_field(name="☠️ /crit", value="Rolls a Critical Injury. Pick **Body** or **Head**.", inline=False)
    e.add_field(name="📻 /weather", value="Night City forecast. **season** is optional (random if empty).", inline=False)
    e.set_footer(text="Not sure what to roll? Ask your GM. // " + FOOTER)
    await i.response.send_message(embed=e, ephemeral=True)


bot.run(TOKEN)
