# 🎬 Telegram Sticker Pack Bot

Sends a ZIP → bot converts all files with FFmpeg → creates a Telegram video sticker pack automatically.

## Supported input formats
Videos: MP4, MOV, AVI, MKV, WEBM, FLV, WMV, M4V, 3GP, TS, MPEG  
Animated: GIF  
Images: PNG, JPG, JPEG, WEBP, BMP, TIFF

All output is converted to VP9 .webm (512×512, ≤3s, 30fps, no audio) per Telegram sticker requirements.

---

## Setup

### 1. Create your Telegram bot
1. Message [@BotFather](https://t.me/BotFather) on Telegram
2. Send `/newbot` and follow the prompts
3. Copy the **bot token** you receive

### 2. Get your Telegram User ID
1. Message [@userinfobot](https://t.me/userinfobot)
2. Copy the numeric **Id** it shows you

### 3. Deploy to Railway

#### A. Push to GitHub
```bash
git init
git add .
git commit -m "initial commit"
git remote add origin https://github.com/YOUR_USERNAME/sticker-bot.git
git push -u origin main
```

#### B. Create Railway project
1. Go to [railway.app](https://railway.app) and sign in with GitHub
2. Click **New Project → Deploy from GitHub repo**
3. Select your repo

#### C. Set environment variables
In Railway dashboard → your service → **Variables**, add:

| Variable   | Value                        |
|------------|------------------------------|
| `BOT_TOKEN` | your token from BotFather   |
| `OWNER_ID`  | your numeric Telegram user ID |

#### D. Deploy
Railway will automatically build the Dockerfile and start the bot.  
Check **Logs** to confirm you see `Bot started.`

---

## Usage

1. Open your bot on Telegram
2. Send `/start`
3. Send a `.zip` file containing your media files
4. Wait for FFmpeg conversion (progress shown)
5. Type a name for your sticker pack
6. Get the `t.me/addstickers/...` link!

---

## Notes
- Max 120 stickers per pack (Telegram limit)
- Max 50 MB ZIP file (Telegram bot file limit)
- Each file is trimmed to 3 seconds max
- Files > 256 KB are re-encoded at a lower bitrate automatically
- The bot is private — only your `OWNER_ID` can use it

## Commands
- `/start` — begin a new sticker pack
- `/cancel` — cancel current operation
