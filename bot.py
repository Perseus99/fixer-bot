"""Fixer Bot: Cyberpunk RED Discord bot. Run: python bot.py (token in .env)."""
import os
import random

import discord
from discord import app_commands
from dotenv import load_dotenv

import dice

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = os.environ.get("GUILD_ID")  # optional: instant command sync to one server

RED = discord.Color.from_rgb(220, 20, 60)
CYAN = discord.Color.from_rgb(0, 240, 255)
YELLOW = discord.Color.from_rgb(252, 238, 10)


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


def roll_field(e: discord.Embed, label: str, r: dict):
    val = f"`{r['text']}`"
    if r.get("explode"):
        val += f"\n💥 **Exploded {r['explode']}**"
    e.add_field(name=f"{label}: {r['total']}", value=val, inline=False)


def crit_fields(e: discord.Embed, c: dict, target: str):
    e.add_field(
        name=f"☠️ CRITICAL INJURY ({target}): {c['name']}",
        value=f"2d6 [{c['dice'][0]}, {c['dice'][1]}] = {c['roll']}\n{c['effect']}\n**+5 Bonus Damage** to HP",
        inline=False,
    )
    e.add_field(name="Quick Fix", value=c["quick"], inline=True)
    e.add_field(name="Treatment", value=c["treat"], inline=True)


@bot.tree.command(name="check", description="Roll dice, e.g. 1d10+12")
@app_commands.describe(dice_expr="Dice, e.g. 1d10+12", comment="What it's for (optional)")
@app_commands.rename(dice_expr="dice")
async def check(i: discord.Interaction, dice_expr: str, comment: str = ""):
    r = dice.roll(dice_expr)
    if not r:
        return await i.response.send_message(BAD.format(dice_expr), ephemeral=True)
    e = discord.Embed(title=comment or "Roll", color=YELLOW if r["explode"] else RED)
    roll_field(e, "Total", r)
    e.set_author(name=i.user.display_name, icon_url=i.user.display_avatar.url)
    await i.response.send_message(embed=e)


@bot.tree.command(name="attack", description="Attack + damage; rolls a Critical Injury on 2+ sixes")
@app_commands.describe(attack="Attack dice, e.g. 1d10+14", damage="Damage dice, e.g. 3d6", target="Body or Head (Aimed Shot)", comment="Weapon/target (optional)")
@app_commands.choices(target=TARGETS)
async def attack(i: discord.Interaction, attack: str, damage: str, target: app_commands.Choice[str], comment: str = ""):
    a = dice.roll(attack)
    dmg = dice.damage(damage)
    if not a or not dmg:
        return await i.response.send_message(BAD.format(attack if not a else damage), ephemeral=True)
    e = discord.Embed(title=comment or "Attack", color=RED)
    roll_field(e, "Attack", a)
    e.add_field(name=f"Damage: {dmg['total']}", value=f"`{dmg['text']}`", inline=False)
    if dmg["crit"]:
        crit_fields(e, dice.crit(target.value), target.name)
    e.set_author(name=i.user.display_name, icon_url=i.user.display_avatar.url)
    await i.response.send_message(embed=e)


@bot.tree.command(name="crit", description="Roll on the Critical Injury table")
@app_commands.choices(target=TARGETS)
async def crit(i: discord.Interaction, target: app_commands.Choice[str]):
    e = discord.Embed(title="Critical Injury", color=RED)
    crit_fields(e, dice.crit(target.value), target.name)
    await i.response.send_message(embed=e)


OPENERS = [
    "Rise and grind, Night City. Here's your forecast.",
    "Good morning, choombas. Time for the weather.",
    "Stay tuned, stay alive. Your forecast is up next.",
    "Keep your heads down and your umbrellas up. Here's the weather.",
]
CLOSERS = [
    "Stay safe out there.",
    "Dress for it. Or don't. Your funeral.",
    "That's the forecast. Back to the music.",
    "Check twice before you step outside.",
]


@bot.tree.command(name="weather", description="Roll Night City weather (Interface RED Vol. 2)")
@app_commands.describe(season="In-game months (random if empty)")
@app_commands.choices(season=[app_commands.Choice(name=v, value=k) for k, v in dice.SEASON_NAMES.items()])
async def weather(i: discord.Interaction, season: app_commands.Choice[str] | None = None):
    w = dice.weather(season.value if season else None)
    s = w["strange"]
    e = discord.Embed(
        title="📻 107.3 MORRO ROCK RADIO: WEATHER",
        description=f"*\"{random.choice(OPENERS)}\"*",
        color=YELLOW if s else CYAN,
    )
    e.add_field(name="📅 Season", value=w["season_name"], inline=True)
    e.add_field(name="🌡️ Temperature", value=w["temp"], inline=True)
    if s:
        e.add_field(name="⚠️ STRANGE WEATHER", value=f"**{s['cond'].upper()}**", inline=False)
        e.add_field(name="⏱️ Duration", value=s["duration"], inline=True)
    else:
        e.add_field(name="🌆 Conditions", value=f"**{w['cond']}**", inline=False)
    e.add_field(name="​", value=f"*\"{random.choice(CLOSERS)}\"*", inline=False)
    e.set_footer(text="Weather effects: Interface RED Vol. 2, pp.18-19")
    await i.response.send_message(embed=e)


@bot.tree.command(name="help", description="How to use Fixer Bot")
async def help_cmd(i: discord.Interaction):
    e = discord.Embed(title="📖 Fixer Bot: How to Roll", color=CYAN,
        description="Type `/` and pick a command. Discord shows a box for each input.")
    e.add_field(name="🎲 /check", value=(
        "Any roll. Most checks are **1d10 + STAT + Skill**.\n"
        "• **dice**: e.g. `1d10+12` (STAT 6 + Skill 6 = 12)\n"
        "• **comment**: what it's for, e.g. `Stealth`\n"
        "A natural 10 adds another d10; a natural 1 subtracts one."), inline=False)
    e.add_field(name="🔫 /attack", value=(
        "Attack and damage in one go.\n"
        "• **attack**: e.g. `1d10+14` (REF + weapon skill)\n"
        "• **damage**: your weapon's damage, e.g. `3d6`\n"
        "• **target**: Body, or Head for an Aimed Shot\n"
        "Two or more 6s on damage rolls a Critical Injury automatically.\n"
        "Your GM tells you if you hit."), inline=False)
    e.add_field(name="☠️ /crit", value="Rolls a Critical Injury. Pick **Body** or **Head**.", inline=False)
    e.add_field(name="📻 /weather", value="Night City forecast. **season** is optional (random if empty).", inline=False)
    e.set_footer(text="Not sure what to roll? Ask your GM.")
    await i.response.send_message(embed=e, ephemeral=True)


bot.run(TOKEN)
