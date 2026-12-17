import asyncio
import os
import threadingimport io
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import discord
from discord import app_commands
from google import genai
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

ai_client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
CANDIDATE_FONTS = [
    ".ttf",
    "font.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def _load_font(font_size: int):
    for path in CANDIDATE_FONTS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, font_size)
            except OSError:
                continue
    return ImageFont.load_default(size=font_size)


def make_gradient_text(
    text: str,
    font_size: int = 120,
    rainbow_colors=(
        (235, 92, 92),    # Đỏ san hô
        (245, 145, 85),   # Cam đào
        (245, 205, 85),   # Vàng tươi
        (125, 215, 115),  # Xanh lá non
        (95, 200, 175),   # Xanh ngọc
    ),
    bg_color=None,
) -> io.BytesIO:
    font = _load_font(font_size)
    temp_img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    temp_draw = ImageDraw.Draw(temp_img)
    bbox = temp_draw.textbbox((0, 0), text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])

    pad_x, pad_y = 30, 24
    width = text_w + pad_x * 2
    height = text_h + pad_y * 2

    mask = Image.new("L", (width, height), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.text((pad_x - bbox[0], pad_y - bbox[1]), text, font=font, fill=255)

    grad = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    grad_draw = ImageDraw.Draw(grad)
    num_segments = max(1, len(rainbow_colors) - 1)

    for x in range(width):
        pos = (x / max(1, width - 1)) * num_segments
        idx = min(int(pos), num_segments - 1)
        local_t = pos - idx

        c1 = rainbow_colors[idx]
        c2 = rainbow_colors[idx + 1]
        r = int(c1[0] + (c2[0] - c1[0]) * local_t)
        g = int(c1[1] + (c2[1] - c1[1]) * local_t)
        b = int(c1[2] + (c2[2] - c1[2]) * local_t)
        grad_draw.line([(x, 0), (x, height)], fill=(r, g, b, 255))

    base_fill = (*bg_color, 255) if bg_color else (0, 0, 0, 0)
    out = Image.new("RGBA", (width, height), base_fill)
    out.paste(grad, (0, 0), mask=mask)

    buf = io.BytesIO()
    out.save(buf, format="PNG")
    buf.seek(0)
    return buf


@client.event
async def on_ready():
    await tree.sync()
    print(f"Logged in as {client.user}")


@client.event
async def on_message(message):
    if message.author == client.user:
        return
    if message.content.startswith("!ask "):
        prompt = message.content[len("!ask ") :].strip()
        if prompt:
            response = ai_client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
            )
            await message.reply(response.text[:2000])
    elif message.content.startswith("!style "):
        text = message.content[len("!style ") :].strip()
        if text:
            if len(text) > 25:
                await message.reply("Nhập ngắn gọn tầm 25 ký tự đổ lại cho chữ to rõ nhé!")
            else:
                try:
                    img_buf = make_gradient_text(text)
                    await message.reply(file=discord.File(img_buf, filename="styled_text.png"))
                except Exception as e:
                    await message.reply(f"Lỗi tạo ảnh chữ: `{e}`")
    elif client.user and client.user.mentioned_in(message):
        prompt = message.content.replace(f"<@{client.user.id}>", "").strip()
        if prompt:
            response = ai_client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
            )
            await message.reply(response.text[:2000])


@tree.command(name="tts", description="Chuyển văn bản thành giọng nói")
async def tts(interaction: discord.Interaction, noi_dung: str):
    await interaction.response.defer()
    filename = f"tts_{interaction.user.id}.mp3"
    try:
        tts_audio = gTTS(text=noi_dung, lang="vi")
        tts_audio.save(filename)
        await interaction.followup.send(file=discord.File(filename))
    except Exception as e:
        await interaction.followup.send(f"Lỗi TTS: {e}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)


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

client.run(os.environ.get("DISCORD_TOKEN"))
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
