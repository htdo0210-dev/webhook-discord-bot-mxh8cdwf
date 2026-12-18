from collections import defaultdict, deque
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
import threading
import time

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
ai_enabled_channels = set()  # Lưu ID các kênh đang bật AI mode tự chat

# Cấu hình ngôn ngữ (mã ngôn ngữ -> tên hiển thị & mã gTTS)
LANGUAGES = {
    "vi": ("Tiếng Việt", "vi"),
    "pt": ("Bồ Đào Nha", "pt"),
    "es": ("Tây Ban Nha", "es"),
    "th": ("Thái", "th"),
    "zh": ("Trung Quốc", "zh-CN"),
    "hi": ("Ấn Độ (Hindi)", "hi"),
    "en": ("Tiếng Anh", "en"),
}

# Lưu ngôn ngữ theo từng server (mặc định là Tiếng Việt)
guild_languages = {}

# Cấu hình anti-spam theo từng server
DEFAULT_SPAM_CONFIG = {
    "similarity": 85,
    "rate_count": 5,
    "rate_seconds": 5,
}
guild_spam_config = defaultdict(lambda: DEFAULT_SPAM_CONFIG.copy())
# Lưu lịch sử tin nhắn gần nhất theo (guild_id, user_id): deque[(timestamp, content)]
user_message_history = defaultdict(lambda: deque(maxlen=20))

CANDIDATE_FONTS = [
    ".ttf",
    "font.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def _get_lang(guild_id):
    code = guild_languages.get(guild_id, "vi")
    return code, LANGUAGES.get(code, ("Tiếng Việt", "vi"))


def ask_ai(prompt: str, guild_id) -> str:
    _, (lang_name, _) = _get_lang(guild_id)
    full_prompt = f"Hãy luôn trả lời bằng {lang_name}.\n\nNgười dùng: {prompt}"
    response = ai_client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=full_prompt,
    )
    return (response.text or "")[:2000]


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


async def check_and_handle_spam(message: discord.Message) -> bool:
    """Trả về True nếu tin nhắn bị phát hiện spam và đã xử lý."""
    if not message.guild or message.author.guild_permissions.manage_messages:
        return False

    cfg = guild_spam_config[message.guild.id]
    similarity_threshold = cfg["similarity"]
    rate_count = cfg["rate_count"]
    rate_seconds = cfg["rate_seconds"]

    now = time.monotonic()
    content = message.content.strip()
    history = user_message_history[(message.guild.id, message.author.id)]

    # Lọc các tin nhắn nằm trong cửa sổ rate_seconds
    recent = [(ts, txt) for ts, txt in history if now - ts <= rate_seconds]
    recent.append((now, content))
    history.clear()
    history.extend(recent)

    # Kiểm tra lặp nội dung tương tự liên tiếp (thang 0 - 100)
    is_similar = False
    if content and len(recent) >= 2:
        prev_txt = recent[-2][1]
        if prev_txt:
            ratio = SequenceMatcher(None, content.lower(), prev_txt.lower()).ratio() * 100
            if ratio >= similarity_threshold:
                is_similar = True

    # Kiểm tra tần suất gửi tin nhắn vượt ngưỡng
    is_rate_exceeded = len(recent) > rate_count

    if is_similar or is_rate_exceeded:
        try:
            await message.delete()
        except (discord.Forbidden, discord.HTTPException):
            pass

        reason = "lặp nội dung giống nhau" if is_similar else "gửi quá nhanh"
        try:
            await message.channel.send(
                f"{message.author.mention} bớt spam ({reason}) nhé.",
                delete_after=4,
            )
        except discord.HTTPException:
            pass
        return True

    return False


@client.event
async def on_ready():
    await tree.sync()
    print(f"Logged in as {client.user}")


@client.event
async def on_message(message):
    if message.author == client.user or message.author.bot:
        return

    if await check_and_handle_spam(message):
        return

    if message.content.startswith("!ask "):
        prompt = message.content[len("!ask ") :].strip()
        if prompt:
            reply = ask_ai(prompt, message.guild.id if message.guild else None)
            await message.reply(reply)
    elif message.content.startswith("!style "):
        text = message.content[len("!style ") :].strip()
        if text:
            if len(text) > 25:
                await message.reply(
                    "Nhập ngắn gọn tầm 25 ký tự đổ lại cho chữ to rõ nhé!"
                )
            else:
                try:
                    img_buf = make_gradient_text(text)
                    await message.reply(
                        file=discord.File(img_buf, filename="styled_text.png")
                    )
                except Exception as e:
                    await message.reply(f"Lỗi tạo ảnh chữ: `{e}`")
    elif client.user and client.user.mentioned_in(message):
        prompt = message.content.replace(f"<@{client.user.id}>", "").strip()
        if prompt:
            reply = ask_ai(prompt, message.guild.id if message.guild else None)
            await message.reply(reply)
    elif (
        not message.content.startswith("!")
        and message.channel.id in ai_enabled_channels
    ):
        prompt = message.content.strip()
        if prompt:
            reply = ask_ai(prompt, message.guild.id if message.guild else None)
            await message.reply(reply)


@tree.command(name="spam-config", description="Configure anti-spam settings")
@app_commands.describe(
    similarity="Message similarity threshold (50-100)",
    rate_count="Max messages",
    rate_seconds="Per X seconds",
)
async def spam_config(
    interaction: discord.Interaction,
    similarity: app_commands.Range[int, 50, 100] | None = None,
    rate_count: app_commands.Range[int, 1, 50] | None = None,
    rate_seconds: app_commands.Range[int, 1, 120] | None = None,
):
    if not interaction.guild_id:
        await interaction.response.send_message(
            "Lệnh này chỉ dùng trong server.", ephemeral=True
        )
        return

    cfg = guild_spam_config[interaction.guild_id]
    if similarity is not None:
        cfg["similarity"] = int(similarity)
    if rate_count is not None:
        cfg["rate_count"] = int(rate_count)
    if rate_seconds is not None:
        cfg["rate_seconds"] = int(rate_seconds)

    await interaction.response.send_message(
        f"Đã cập nhật anti-spam:\n"
        f"- `similarity`: **{cfg['similarity']}**\n"
        f"- `rate_count`: **{cfg['rate_count']}**\n"
        f"- `rate_seconds`: **{cfg['rate_seconds']}**"
    )


@tree.command(name="ping", description="Kiểm tra độ trễ kết nối mạng của bot")
async def ping(interaction: discord.Interaction):
    start = time.perf_counter()
    gateway_ms = round(client.latency * 1000)
    await interaction.response.send_message(
        f"Pong! Gateway: **{gateway_ms} ms** | Đang đo phản hồi..."
    )
    rtt_ms = round((time.perf_counter() - start) * 1000)
    await interaction.edit_original_response(
        content=f"Pong! Gateway: **{gateway_ms} ms** | Phản hồi: **{rtt_ms} ms**"
    )


@tree.command(
    name="language", description="Chọn ngôn ngữ trả lời của AI và giọng đọc TTS"
)
@app_commands.choices(
    ngon_ngu=[
        app_commands.Choice(name="Tiếng Việt", value="vi"),
        app_commands.Choice(name="Bồ Đào Nha", value="pt"),
        app_commands.Choice(name="Tây Ban Nha", value="es"),
        app_commands.Choice(name="Thái", value="th"),
        app_commands.Choice(name="Trung Quốc", value="zh"),
        app_commands.Choice(name="Ấn Độ (Hindi)", value="hi"),
        app_commands.Choice(name="Tiếng Anh", value="en"),
    ]
)
async def language(
    interaction: discord.Interaction, ngon_ngu: app_commands.Choice[str]
):
    guild_languages[interaction.guild_id] = ngon_ngu.value
    await interaction.response.send_message(
        f"Đã đổi ngôn ngữ của bot sang **{ngon_ngu.name}**."
    )


@tree.command(
    name="ai-channel", description="Enable or disable AI mode for this channel"
)
@app_commands.describe(value="Bật (true) hoặc tắt (false) chế độ AI cho kênh này")
async def ai_channel(interaction: discord.Interaction, value: bool):
    channel_id = interaction.channel_id
    if value:
        ai_enabled_channels.add(channel_id)
        await interaction.response.send_message(
            f"Đã **BẬT** AI mode cho kênh <#{channel_id}>."
        )
    else:
        ai_enabled_channels.discard(channel_id)
        await interaction.response.send_message(
            f"Đã **TẮT** AI mode cho kênh <#{channel_id}>."
        )


@tree.command(name="tts", description="Chuyển văn bản thành giọng nói")
async def tts(interaction: discord.Interaction, noi_dung: str):
    await interaction.response.defer()
    _, (_, gtts_lang) = _get_lang(interaction.guild_id)
    filename = f"tts_{interaction.user.id}.mp3"
    try:
        tts_audio = gTTS(text=noi_dung, lang=gtts_lang)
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
