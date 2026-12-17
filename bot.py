import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import discord
from discord.ext import commands, tasks

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# Danh sách kênh bị tắt AI
disabled_ai_channels = set()
# Biến cấu hình auto main và spam nội dung
auto_channel_id = None
spam_message_content = "Nova xin chào sếp Thế Anh!"


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    if not background_spam_task.is_running():
        background_spam_task.start()


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    # Xử lý tính năng tắt lệnh AI trong kênh
    if message.channel.id in disabled_ai_channels:
        await bot.process_commands(message)
        return

    # Tính năng Main Chat
    if message.content.startswith("!chat") or not message.content.startswith("!"):
        text = (
            message.content[len("!chat") :].strip()
            if message.content.startswith("!chat")
            else message.content
        )
        if text:
            await message.channel.send(
                f"Sếp Thế Anh nói chuẩn quá <a:greencheck:1555998397549256815> (Phản hồi: {text})"
            )

    await bot.process_commands(message)


@bot.command(name="toggleai")
async def toggleai(ctx):
    if ctx.channel.id in disabled_ai_channels:
        disabled_ai_channels.remove(ctx.channel.id)
        await ctx.send("Đã BẬT AI trong kênh này <a:greencheck:1555998397549256815>")
    else:
        disabled_ai_channels.add(ctx.channel.id)
        await ctx.send("Đã TẮT AI trong kênh này <:abc_chongu:1570025315592310836>")


@bot.command(name="tts")
async def tts(ctx, *, text: str):
    if ctx.author.voice:
        channel = ctx.author.voice.channel
        if ctx.voice_client:
            vc = ctx.voice_client
        else:
            vc = await channel.connect()

        # Giả lập phát TTS
        await ctx.send(
            f"Đang đọc voice cho sếp: {text} <:alrightttttttt:1570025391555477576>"
        )
    else:
        await ctx.send(
            "Sếp phải vào phòng voice trước đã chứ <:dogum:1570291745810284575>"
        )


@bot.command(name="automain")
async def automain(ctx, channel_id: int):
    global auto_channel_id
    auto_channel_id = channel_id
    await ctx.send(
        f"Đã đặt kênh auto main là <#{channel_id}> <a:greencheck:1555998397549256815>"
    )


@bot.command(name="setspam")
async def setspam(ctx, *, content: str):
    global spam_message_content
    spam_message_content = content
    await ctx.send(
        f"Đã đổi nội dung spam thành: `{content}` <a:greencheck:1555998397549256815>"
    )


@tasks.loop(seconds=60)
async def background_spam_task():
    if auto_channel_id:
        channel = bot.get_channel(auto_channel_id)
        if channel:
            await channel.send(spam_message_content)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass


def run_web():
    port = int(os.environ.get("PORT", 10000))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()


threading.Thread(target=run_web, daemon=True).start()

token = os.getenv("DISCORD_TOKEN") or "YOUR_BOT_TOKEN"
bot.run(token)
