import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import discord
from discord.ext import commands, tasks
from google import genai
from gtts import gTTS

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# Khởi tạo Gemini client (nếu có GEMINI_API_KEY)
gemini_api_key = os.getenv("GEMINI_API_KEY")
ai_client = genai.Client(api_key=gemini_api_key) if gemini_api_key else None

# Bộ emoji có sẵn để bot dùng linh hoạt
EMOJI_OK = "<a:greencheck:1555998397549256815>"
EMOJI_OFF = "<:abc_chongu:1570025315592310836>"
EMOJI_TTS = "<:alrightttttttt:1570025391555477576>"
EMOJI_WARN = "<:dogum:1570291745810284575>"

NOVA_EMOJI_GUIDE = (
    f"Bạn là trợ lý AI tên Nova. Hãy trả lời tự nhiên, gọn gàng bằng tiếng Việt "
    f"và thỉnh thoảng chèn hợp lý các emoji sau nếu phù hợp: {EMOJI_OK}, {EMOJI_TTS}, {EMOJI_WARN}."
)

# Danh sách kênh bị tắt AI
disabled_ai_channels = set()

# Cấu hình Auto Main (chỉ hoạt động đúng 1 kênh được chọn)
auto_main_channel_id = None

# Cấu hình Spam 1 nội dung trong 1 kênh
spam_channel_id = None
spam_message_content = "Xin chào!"
spam_enabled = True


def ask_nova_ai(prompt: str) -> str:
    if not ai_client:
        return f"Chưa có GEMINI_API_KEY nên tạm phản hồi: {prompt} {EMOJI_WARN}"
    try:
        response = ai_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=f"{NOVA_EMOJI_GUIDE}\n\nNgười dùng nói: {prompt}",
        )
        text = (response.text or "").strip()
        if not text:
            return f"Đang suy nghĩ chút... {EMOJI_TTS}"
        return text[:2000]
    except Exception:
        return f"Có lỗi khi gọi AI, thử lại sau nhé {EMOJI_WARN}"


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    if not background_spam_task.is_running():
        background_spam_task.start()


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    # Nếu là lệnh (!) thì giao cho commands.Bot xử lý
    if message.content.startswith("!"):
        await bot.process_commands(message)
        return

    # Kiểm tra kênh có đang bị tắt AI không
    if message.channel.id in disabled_ai_channels:
        return

    text = message.content.strip()
    if not text:
        return

    # Main Chat: chạy khi gõ trong kênh auto_main_channel_id (nếu đã đặt)
    # hoặc khi không đặt kênh auto main thì chạy ở mọi kênh chưa tắt AI
    if auto_main_channel_id is None or message.channel.id == auto_main_channel_id:
        reply = ask_nova_ai(text)
        await message.channel.send(reply)


@bot.command(name="toggleai")
async def toggleai(ctx):
    if ctx.channel.id in disabled_ai_channels:
        disabled_ai_channels.remove(ctx.channel.id)
        await ctx.send(f"Đã BẬT AI trong kênh này {EMOJI_OK}")
    else:
        disabled_ai_channels.add(ctx.channel.id)
        await ctx.send(f"Đã TẮT AI trong kênh này {EMOJI_OFF}")


@bot.command(name="tts")
async def tts(ctx, *, text: str):
    if ctx.author.voice:
        channel = ctx.author.voice.channel
        if not ctx.voice_client:
            await channel.connect()

    filename = f"tts_{ctx.author.id}.mp3"
    try:
        tts_audio = gTTS(text=text, lang="vi")
        tts_audio.save(filename)
        await ctx.send(
            content=f"Đang đọc: {text[:1500]} {EMOJI_TTS}",
            file=discord.File(filename),
        )
    except Exception as e:
        await ctx.send(f"Lỗi tạo TTS {EMOJI_WARN}: `{e}`")
    finally:
        if os.path.exists(filename):
            os.remove(filename)


@bot.command(name="automain")
async def automain(ctx, channel_id: int = None):
    global auto_main_channel_id
    if channel_id is None:
        auto_main_channel_id = None
        await ctx.send(
            f"Đã tắt giới hạn kênh Auto Main (AI chat mọi kênh chưa tắt) {EMOJI_OK}"
        )
        return
    auto_main_channel_id = channel_id
    await ctx.send(f"Đã đặt kênh Auto Main là <#{channel_id}> {EMOJI_OK}")


@bot.command(name="setspam")
async def setspam(ctx, channel_id: int, *, content: str):
    global spam_channel_id, spam_message_content, spam_enabled
    spam_channel_id = channel_id
    spam_message_content = content
    spam_enabled = True
    await ctx.send(
        f"Đã đặt spam ở <#{channel_id}> với nội dung: `{content}` {EMOJI_OK}"
    )


@bot.command(name="togglespam")
async def togglespam(ctx):
    global spam_enabled
    spam_enabled = not spam_enabled
    trang_thai = "BẬT" if spam_enabled else "TẮT"
    await ctx.send(f"Đã {trang_thai} vòng lặp spam {EMOJI_OK}")


@tasks.loop(seconds=60)
async def background_spam_task():
    if spam_enabled and spam_channel_id:
        channel = bot.get_channel(spam_channel_id)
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
