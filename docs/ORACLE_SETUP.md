# Fixer Bot on Oracle Cloud (Always Free)

## 1. Account
1. Sign up at oracle.com/cloud/free. A card is needed for verification. Always Free resources aren't charged.
2. Pick a **home region** near you (one near you). This can't be changed later.

## 2. Create the server
1. Menu → **Compute → Instances → Create instance**.
2. Image: **Ubuntu 24.04**. Shape: **VM.Standard.E2.1.Micro** (Always Free, 1 GB RAM). That's plenty for this bot.
   - If it says "out of capacity", try another Availability Domain, or use **VM.Standard.A1.Flex** with 1 OCPU / 6 GB.
3. Under **Add SSH keys**, click **Save private key**. Keep that file safe.
4. Click **Create**. When it's running, copy the **Public IP**.

## 3. Connect
From a terminal on your PC (Windows: PowerShell):
```
ssh -i path/to/your-key.key ubuntu@YOUR_PUBLIC_IP
```

## 4. Install the bot
On the server:
```
sudo apt update && sudo apt install -y python3-venv
mkdir ~/fixer-bot && cd ~/fixer-bot
```
Copy `bot.py`, `dice.py`, `requirements.txt` from your PC (run this on **your PC**, not the server):
```
scp -i path/to/your-key.key *.py requirements.txt ubuntu@YOUR_PUBLIC_IP:~/fixer-bot/
```
Back on the server:
```
cd ~/fixer-bot
python3 -m venv venv
venv/bin/pip install -r requirements.txt
nano .env
```
Paste this into the file, then save (Ctrl+O, Enter, Ctrl+X):
```
DISCORD_TOKEN=your-bot-token
GUILD_ID=your-server-id
```
(Server ID: in Discord, turn on Settings → Advanced → Developer Mode, then right-click your server → Copy Server ID.)

Test it with `venv/bin/python bot.py`. When it shows as online and `/check` works, press Ctrl+C.

## 5. Keep it running 24/7
```
sudo tee /etc/systemd/system/fixer-bot.service > /dev/null <<'UNIT'
[Unit]
Description=Fixer Bot Discord bot
After=network-online.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/fixer-bot
ExecStart=/home/ubuntu/fixer-bot/venv/bin/python bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl enable --now fixer-bot
```
Check: `sudo systemctl status fixer-bot`  ·  Logs: `journalctl -u fixer-bot -f`
After updating files: `sudo systemctl restart fixer-bot`

## ⚠️ Idle reclaim
Oracle may reclaim Always Free instances that stay under 20% CPU and network for 7 days, and a dice bot will look idle. Many users avoid this by upgrading the account to **Pay As You Go**, which is still free if you stay within Always Free limits, but Oracle's docs don't promise that. Check your Oracle email for reclaim warnings.
