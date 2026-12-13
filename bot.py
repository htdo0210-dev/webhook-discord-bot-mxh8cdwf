import os
import discord
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from discord import app_commands
from google import genai

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)

ai_client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))

@client.event
async def on_ready():
    await tree.sync()
    print(f"Logged in as {client.user}")

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if client.user.mentioned_in(message):
        prompt = message.content.replace(f"<@{client.user.id}>", "").strip()
        response = ai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        await message.reply(response.text[:2000])

@tree.command(name="tts", description="Chuyển văn bản thành giọng nói")
async def tts(interaction: discord.Interaction, noi_dung: str):
    await interaction.response.defer()
    try:
        # Dán code tạo file âm thanh TTS của bạn vào đây
        # Ví dụ gửi file: await interaction.followup.send(file=discord.File("out.mp3"))
        await interaction.followup.send(f"Đã nhận nội dung: {noi_dung}")
    except Exception as e:
        await interaction.followup.send(f"Lỗi TTS: {e}")


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass

def run_web():
    port = int(os.environ.get("PORT", 10000))

threading.Thread(target=run_web, daemon=True).start()

client.run(os.environ.get("DISCORD_TOKEN"))
