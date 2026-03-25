import os
import zipfile
import shutil
import asyncio
import logging
import subprocess
import uuid
from pathlib import Path
from telegram import Update, InputSticker
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_ID = int(os.environ["OWNER_ID"])  # Your Telegram numeric user ID

# Conversation states
WAITING_FOR_ZIP, WAITING_FOR_NAME = range(2)

# Supported input extensions
SUPPORTED_EXTS = {
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".flv", ".wmv",
    ".m4v", ".3gp", ".ts", ".mpeg", ".mpg",
    ".gif",
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff",
}

# ── FFmpeg conversion ──────────────────────────────────────────────────────────

def is_image(path: Path) -> bool:
    return path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}

def convert_to_sticker(input_path: Path, output_path: Path) -> bool:
    """
    Convert any supported file to a Telegram video sticker (.webm VP9).
    Requirements: 512x512, ≤3s, 30fps, no audio, ≤256KB.
    Returns True on success.
    """
    try:
        if is_image(input_path):
            # Static image → 3-second looping webm
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1",
                "-i", str(input_path),
                "-t", "3",
                "-vf", (
                    "scale=512:512:force_original_aspect_ratio=decrease,"
                    "pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
                    "fps=30,format=yuva420p"
                ),
                "-c:v", "libvpx-vp9",
                "-b:v", "200k",
                "-crf", "10",
                "-an",
                "-auto-alt-ref", "0",
                str(output_path),
            ]
        else:
            # Video / GIF → trim to 3s, scale, strip audio
            cmd = [
                "ffmpeg", "-y",
                "-i", str(input_path),
                "-t", "3",
                "-vf", (
                    "scale=512:512:force_original_aspect_ratio=decrease,"
                    "pad=512:512:(ow-iw)/2:(oh-ih)/2:color=0x00000000,"
                    "fps=30,format=yuva420p"
                ),
                "-c:v", "libvpx-vp9",
                "-b:v", "200k",
                "-crf", "10",
                "-an",
                "-auto-alt-ref", "0",
                str(output_path),
            ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            logger.error(f"FFmpeg error for {input_path.name}:\n{result.stderr}")
            return False

        # Check file size ≤ 256 KB
        size_kb = output_path.stat().st_size / 1024
        if size_kb > 256:
            logger.warning(f"{output_path.name} is {size_kb:.1f} KB — re-encoding with lower bitrate")
            # Re-encode with tighter bitrate
            cmd[cmd.index("-b:v") + 1] = "100k"
            cmd[cmd.index("-crf") + 1] = "33"
            subprocess.run(cmd, capture_output=True, timeout=120)

        return output_path.exists()

    except subprocess.TimeoutExpired:
        logger.error(f"FFmpeg timed out on {input_path.name}")
        return False
    except Exception as e:
        logger.error(f"Conversion error for {input_path.name}: {e}")
        return False


# ── Helpers ────────────────────────────────────────────────────────────────────

def sanitize_pack_name(name: str, bot_username: str) -> str:
    """Pack name must be alphanumeric + underscores, end with _by_<botname>."""
    safe = "".join(c if c.isalnum() or c == "_" else "_" for c in name)
    safe = safe.strip("_")[:32]
    return f"{safe}_by_{bot_username}"

def cleanup(*dirs):
    for d in dirs:
        if Path(d).exists():
            shutil.rmtree(d)


# ── Handlers ───────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("Sorry, this is a private bot.")
        return

    await update.message.reply_text(
        "👋 *Sticker Pack Bot*\n\n"
        "Send me a *ZIP file* containing your videos, GIFs, or images "
        "and I'll convert them and create a Telegram sticker pack for you.\n\n"
        "Supported formats: MP4, MOV, AVI, MKV, GIF, PNG, JPG, WEBP, and more.",
        parse_mode="Markdown",
    )
    return WAITING_FOR_ZIP


async def receive_zip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return

    doc = update.message.document
    if not doc or not doc.file_name.lower().endswith(".zip"):
        await update.message.reply_text("⚠️ Please send a `.zip` file.")
        return WAITING_FOR_ZIP

    if doc.file_size > 50 * 1024 * 1024:  # 50 MB guard
        await update.message.reply_text("⚠️ ZIP is too large (max 50 MB).")
        return WAITING_FOR_ZIP

    status = await update.message.reply_text("📥 Downloading ZIP...")

    session_id = uuid.uuid4().hex[:8]
    work_dir = Path(f"/tmp/stickers_{session_id}")
    input_dir = work_dir / "input"
    output_dir = work_dir / "output"
    input_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    zip_path = work_dir / "upload.zip"
    tg_file = await doc.get_file()
    await tg_file.download_to_drive(str(zip_path))

    # Extract
    try:
        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(input_dir)
    except zipfile.BadZipFile:
        await status.edit_text("❌ That doesn't look like a valid ZIP file.")
        cleanup(work_dir)
        return WAITING_FOR_ZIP

    # Collect supported files (skip __MACOSX junk, hidden files)
    files = sorted([
        p for p in input_dir.rglob("*")
        if p.is_file()
        and p.suffix.lower() in SUPPORTED_EXTS
        and not any(part.startswith(".") or part == "__MACOSX" for part in p.parts)
    ])

    if not files:
        await status.edit_text("❌ No supported files found in the ZIP.")
        cleanup(work_dir)
        return WAITING_FOR_ZIP

    # Telegram sticker packs max 120 stickers
    if len(files) > 120:
        files = files[:120]
        await update.message.reply_text("⚠️ Only the first 120 files will be used (Telegram limit).")

    await status.edit_text(f"⚙️ Converting {len(files)} file(s) with FFmpeg... this may take a minute.")

    converted = []
    failed = []
    for i, f in enumerate(files, 1):
        out = output_dir / f"{i:03d}.webm"
        ok = await asyncio.to_thread(convert_to_sticker, f, out)
        if ok:
            converted.append(out)
        else:
            failed.append(f.name)

    if not converted:
        await status.edit_text("❌ All conversions failed. Check that your files are valid media.")
        cleanup(work_dir)
        return WAITING_FOR_ZIP

    msg = f"✅ Converted {len(converted)}/{len(files)} file(s)."
    if failed:
        msg += f"\n⚠️ Failed: {', '.join(failed[:5])}" + (" …" if len(failed) > 5 else "")

    await status.edit_text(msg)

    # Stash data for next step
    context.user_data["converted"] = converted
    context.user_data["work_dir"] = work_dir

    await update.message.reply_text(
        "📝 What would you like to name the sticker pack?\n"
        "_(Use letters, numbers, underscores only)_",
        parse_mode="Markdown",
    )
    return WAITING_FOR_NAME


async def receive_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return

    raw_name = update.message.text.strip()
    bot_username = context.bot.username
    pack_name = sanitize_pack_name(raw_name, bot_username)
    pack_title = raw_name[:64]

    converted: list[Path] = context.user_data.get("converted", [])
    work_dir: Path = context.user_data.get("work_dir")

    if not converted:
        await update.message.reply_text("❌ No converted files found. Please start over.")
        return ConversationHandler.END

    status = await update.message.reply_text(f"🚀 Creating sticker pack `{pack_name}`...", parse_mode="Markdown")

    try:
        # Build InputSticker list
        sticker_objects = []
        for webm in converted:
            sticker_objects.append(
                InputSticker(
                    sticker=open(webm, "rb"),
                    emoji_list=["⭐"],
                    format="video",
                )
            )

        # Create the sticker set (first sticker bootstraps it)
        first = sticker_objects[0]
        await context.bot.create_new_sticker_set(
            user_id=OWNER_ID,
            name=pack_name,
            title=pack_title,
            stickers=[first],
            sticker_type="regular",
        )

        # Add remaining stickers
        for s in sticker_objects[1:]:
            await context.bot.add_sticker_to_set(
                user_id=OWNER_ID,
                name=pack_name,
                sticker=s,
            )

        await status.edit_text(
            f"🎉 *Sticker pack created!*\n\n"
            f"👉 [Add it to Telegram](https://t.me/addstickers/{pack_name})\n\n"
            f"_{len(converted)} stickers added._",
            parse_mode="Markdown",
        )

    except Exception as e:
        logger.error(f"Sticker set creation error: {e}")
        err = str(e)
        if "STICKERSET_INVALID" in err or "name" in err.lower():
            await status.edit_text(
                f"❌ Pack name `{pack_name}` is invalid or already taken. "
                "Try /start again with a different name.",
                parse_mode="Markdown",
            )
        else:
            await status.edit_text(f"❌ Failed to create sticker pack:\n`{err}`", parse_mode="Markdown")

    finally:
        cleanup(work_dir)
        context.user_data.clear()

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    work_dir = context.user_data.get("work_dir")
    if work_dir:
        cleanup(work_dir)
    context.user_data.clear()
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start", start),
            MessageHandler(filters.Document.FileExtension("zip"), receive_zip),
        ],
        states={
            WAITING_FOR_ZIP: [
                MessageHandler(filters.Document.FileExtension("zip"), receive_zip),
            ],
            WAITING_FOR_NAME: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_name),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        allow_reentry=True,
    )

    app.add_handler(conv)
    logger.info("Bot started.")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
