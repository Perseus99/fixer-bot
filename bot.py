"""Fixer Bot: Cyberpunk RED Discord bot. Run: python bot.py (token in .env)."""
import os

import discord
from discord import app_commands
from dotenv import load_dotenv

import dice

load_dotenv()
TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = os.environ.get("GUILD_ID")  # optional: instant command sync to one server

RED = discord.Color.from_rgb(220, 20, 60)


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


def fmt_skill(r, base):
    line = f"1d10 **[{r['die']}]** + {base}"
    if r["extra"]:
        line += f" ({r['note']})"
    return line


@bot.tree.command(name="roll", description="Skill check: STAT + Skill + 1d10")
@app_commands.describe(stat="STAT value", skill="Skill level", mod="Modifiers (optional)", label="What you're rolling (optional)")
async def roll(i: discord.Interaction, stat: int, skill: int, mod: int = 0, label: str = ""):
    base = stat + skill + mod
    r = dice.skill_roll(base)
    e = discord.Embed(title=f"🎲 {label or 'Skill Check'}", color=RED)
    e.add_field(name=f"Total: {r['total']}", value=fmt_skill(r, base), inline=False)
    await i.response.send_message(embed=e)


@bot.tree.command(name="check", description="Skill check vs a DV (must beat it; ties go to the defender)")
@app_commands.describe(stat="STAT value", skill="Skill level", dv="Difficulty Value", mod="Modifiers (optional)", label="What you're rolling (optional)")
async def check(i: discord.Interaction, stat: int, skill: int, dv: int, mod: int = 0, label: str = ""):
    base = stat + skill + mod
    r = dice.skill_roll(base)
    ok = r["total"] > dv
    e = discord.Embed(
        title=f"🎲 {label or 'Skill Check'} vs DV{dv}",
        color=discord.Color.green() if ok else RED,
    )
    e.add_field(name=f"Total: {r['total']}: {'SUCCESS' if ok else 'FAIL'}", value=fmt_skill(r, base), inline=False)
    await i.response.send_message(embed=e)


@bot.tree.command(name="dmg", description="Damage: Xd6. Two or more 6s = Critical Injury")
@app_commands.describe(dice_count="Number of d6", bonus="Flat bonus (optional)")
async def dmg(i: discord.Interaction, dice_count: app_commands.Range[int, 1, 20], bonus: int = 0):
    r = dice.damage_roll(dice_count, bonus)
    shown = " ".join(f"**[{x}]**" if x == 6 else f"[{x}]" for x in r["dice"])
    e = discord.Embed(title=f"💥 Damage {dice_count}d6{f'+{bonus}' if bonus else ''}", color=RED)
    e.add_field(name=f"Total: {r['total']}", value=shown, inline=False)
    if r["crit"]:
        e.add_field(name="☠️ CRITICAL INJURY", value="Roll 2d6 on the Critical Injury table. +5 Bonus Damage straight to HP.", inline=False)
    await i.response.send_message(embed=e)


@bot.tree.command(name="r", description="Any dice, e.g. 2d6+3 or 1d10")
@app_commands.describe(expr="Dice expression like 2d6+3")
async def r(i: discord.Interaction, expr: str):
    res = dice.generic_roll(expr)
    if not res:
        await i.response.send_message("Use a format like `2d6+3` (max 100 dice).", ephemeral=True)
        return
    mod = f" {'+' if res['mod'] >= 0 else '-'} {abs(res['mod'])}" if res["mod"] else ""
    await i.response.send_message(f"🎲 `{expr}` → {res['dice']}{mod} = **{res['total']}**")


@bot.tree.command(name="weather", description="Roll Night City weather (Interface RED Vol. 2)")
@app_commands.describe(season="In-game months")
@app_commands.choices(season=[
    app_commands.Choice(name="December to February", value="dec-feb"),
    app_commands.Choice(name="March to May", value="mar-may"),
    app_commands.Choice(name="June to August", value="jun-aug"),
    app_commands.Choice(name="September to November", value="sep-nov"),
])
async def weather(i: discord.Interaction, season: app_commands.Choice[str]):
    w = dice.weather_roll(season.value)
    e = discord.Embed(title=f"🌆 Night City Weather: {season.name}", color=RED)
    e.add_field(name="Temperature", value=f"{w['temp']} (rolled {w['temp_roll']})", inline=False)
    if w["strange"]:
        s = w["strange"]
        e.add_field(name="⚠️ Strange Weather", value=f"**{s['cond']}** (rolled {s['cond_roll']})\nLasts {s['duration']} (rolled {s['dur_roll']})", inline=False)
    else:
        e.add_field(name="Conditions", value=f"{w['cond']} (rolled {w['cond_roll']})", inline=False)
    e.set_footer(text="Effects: Interface RED Vol. 2, pp.18-19")
    await i.response.send_message(embed=e)


bot.run(TOKEN)
