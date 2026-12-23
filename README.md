# Fixer Bot

A free Discord bot for running **Cyberpunk RED** tabletop games: exploding d10 checks, attacks with
automatic Critical Injuries, a combat tracker with HP/SP and Death Saves, Night City weather
broadcasts, Hustle, and optional character sheets read from Google Sheets.

## Commands

| Command | What it does |
|---|---|
| `/check` | Skill check. `dice:1d10+12` or `skill:Handgun` from a linked sheet, optional `dv`. Natural 10/1 explode (Core p.130). Also rolls Role Abilities (⭐ entries): Interface, Charismatic Impact, Credibility, Backup, Haggle, Tech Expertise, Medtech. |
| `/dice` | Plain dice, e.g. `2d6+3`. `explode:True` makes a lone 1d10 explode/drop like `/check`. |
| `/attack` | To hit + damage. 2+ sixes roll a Critical Injury. Options: `weapon`, `at` (target), `dv`, `half_armor`, `autofire`, `shots` (1-4 separate attacks). REF 8+ targets get a Dodge step after a hit. |
| `/crit` | Roll on the Critical Injury table (Body / Head). |
| `/weather` | Night City weather as a radio broadcast, with effects table. |
| `/hustle` | A week of Hustle using Role + Rank. |
| `/link`, `/sheet`, `/portrait` | Link a Google Sheet, check the link, add a character picture. |
| `/init …` | Combat tracker: `start join add next hit heal set crit undo remove gm show end restore`. Dead NPCs leave the queue (PCs stay). Players can end their own turn with `next`; `end` asks to confirm and `restore` brings the fight back. `add group:True` = NPC squad sharing one turn; `add join_group:` adds a member with its own stats (e.g. a lieutenant); `remove whole_group:True` removes a squad. |
| `/net …` | NET Architecture map as a neon image: `new` (Core random generator, house-rule sizes Tiny–Large with a chosen goal floor, or blank; branches can loop back), `set branch reveal move status gm show end`. |
| `/luck …` | GM LUCK tracker: pinned panel with a button per player (up to 5), logs each spend (+2 before / reroll after), Undo, New session refill (Core p.70), `log` by session. |
| `/help` | Beginner-friendly guide (only the caller sees it). |

GM-only commands work for anyone with the `GM_ROLE` Discord role (default `Storyteller`) or *Manage Server*.

## Setup

1. Create a bot at <https://discord.com/developers/applications> (Bot tab → Reset Token).
   Invite it with the `bot` + `applications.commands` scopes and Send Messages, Embed Links,
   Attach Files and (optional) Pin Messages.
2. Python 3.10+:
   ```
   python -m venv venv
   venv/bin/pip install -r requirements.txt
   cp env.example .env      # then put your token in .env
   venv/bin/python bot.py
   ```
3. Free 24/7 hosting walkthrough: [docs/ORACLE_SETUP.md](docs/ORACLE_SETUP.md)
4. Optional Google Sheets linking: [docs/SHEETS_SETUP.md](docs/SHEETS_SETUP.md) and
   [docs/SHEET_LAYOUT.md](docs/SHEET_LAYOUT.md)
5. Ready-made character sheet that already matches this layout:
   [make your own copy](https://docs.google.com/spreadsheets/d/1nkFgSEZs7DZdu7TAjrEPhBXdVoijD2_ILg-xTYSGqPg/copy). Set "Bonus eddies" on its Preface tab if your table uses one.

## Files

| File | Purpose |
|---|---|
| `bot.py` | Discord commands and embeds |
| `dice.py` | Dice parsing, exploding d10, crit tables, weather tables |
| `combat.py` | Initiative, damage/armor, wound states, Death Saves, autofire (pure logic) |
| `hustle.py` | Hustle tables |
| `netmap.py` | NET map generator and image renderer |
| `luck.py` | LUCK tracker pools and log |
| `sheets.py` | Read-only Google Sheets access |

Runtime files (`.env`, `google-key.json`, `links.json`, `fights.json`, `nets.json`, `luck.json`, `portraits/`) are git-ignored.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License and legal

Code: [MIT](LICENSE).

Fixer Bot is unofficial content provided under the
[Homebrew Content Policy of R. Talsorian Games](https://rtalsoriangames.com/homebrew-content-policy/)
and is not approved or endorsed by RTG. This content references materials that are the property of
R. Talsorian Games and its licensees.
