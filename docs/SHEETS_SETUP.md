# Connect Fixer Bot to Google Sheets (read-only)

## 1. Make a Google service account (one time, ~15 min)
1. Go to https://console.cloud.google.com and sign in.
2. Top bar: project dropdown → **New Project** → name it `fixer-bot` → **Create**. Make sure it's selected.
3. Menu ☰ → **APIs & Services → Library** → search **Google Sheets API** → **Enable**.
4. Menu ☰ → **IAM & Admin → Service Accounts** → **Create service account**.
   Name: `fixer-bot` → **Create and continue** → skip roles → **Done**.
5. Click the new account → **Keys** tab → **Add key → Create new key → JSON** → **Create**.
   A file downloads. Rename it to `google-key.json` and put it in your Bot folder.
   ⚠️ This file is a password. Never share it or post it in Discord.
6. Copy the account's email (looks like `fixer-bot@fixer-bot-xxxx.iam.gserviceaccount.com`).
   Players need it to share their sheets.

## 2. Update the server
From your Bot folder in PowerShell:
```
scp -i YOUR-KEY.key bot.py sheets.py hustle.py requirements.txt google-key.json ubuntu@YOUR_SERVER_IP:~/fixer-bot/
ssh -i YOUR-KEY.key ubuntu@YOUR_SERVER_IP
```
On the server:
```
cd ~/fixer-bot
chmod 600 google-key.json
venv/bin/pip install -r requirements.txt
sudo systemctl restart fixer-bot
sudo systemctl status fixer-bot
```

## 3. Each player (once)
1. Open their character sheet (see docs/SHEET_LAYOUT.md) → **Share** → paste the bot's email → **Viewer** → uncheck "Notify" → **Share**.
2. In Discord: `/link sheet_url:<their sheet link>`
3. Check with `/sheet`.

The bot only reads the sheet. It never changes anything.

## Optional
- GM role name: the bot lets anyone with the `Storyteller` role (or Manage Server) roll for players.
  To use another role name, add `GM_ROLE=YourRole` to `.env` and restart.
