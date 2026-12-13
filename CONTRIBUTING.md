# Contributing to Fixer Bot

Thanks for helping! A few ground rules:

1. **Rules accuracy first.** Anything rules-related must cite the book and page
   (e.g. `# Core p.187`) in a code comment. Don't invent rules or lore.
2. **Respect RTG's Homebrew Content Policy.** Summarize rules rather than pasting book text;
   tables only where the feature needs them. Never add RTG art, logos or PDFs.
3. **Read-only sheets.** The bot must never write to a player's Google Sheet.
4. **Beginner-friendly.** New players use this bot. Keep command options clear and update `/help`.
5. **Never commit secrets** (`.env`, `google-key.json`, tokens). They're in `.gitignore`.

## Workflow

1. Fork the repo and create a branch: `git checkout -b feature/my-thing`
2. Keep pure game logic in `dice.py` / `combat.py` (easy to test) and Discord code in `bot.py`.
3. Check it compiles: `python -m py_compile *.py`, and try it on a test server.
4. Open a pull request describing what changed and which book pages you used.

Bugs and ideas: open an issue using the templates.
