import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import discord
from discord.ext import commands
from openai import OpenAI

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]
OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")

client = OpenAI(
    api_key=OPENAI_API_KEY,
    base_url=OPENAI_BASE_URL,
)

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        pass

def run_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), HealthHandler).serve_forever()

@bot.event
async def on_ready(): 
    await bot.tree.sync()
    print(f"Bot da online: {bot.user}")

@bot.command()
async def ask(ctx, *, cau_hoi: str):
    await ctx.typing()
    try:
        res = client.chat.completions.create(
            model="qwen/qwen3.8-27b",
            messages=[
                {"role": "system", "content": "Bạn là trợ lý AI thông minh và hài hước."},
                {"role": "user", "content": cau_hoi},
            ],
        )
        tra_loi = res.choices[0].message.content
        await ctx.reply(tra_loi[:2000])
    except Exception as e:
            await ctx.reply(f"Lỗi: {e}")

@bot.tree.command(name="tts", description="Chuyển văn bản thành giọng nói")
async def tts(interaction: discord.Interaction, noi_dung: str):
    await interaction.response.defer()
    try:
        # Dán code TTS của bạn vào đây
        await interaction.followup.send(f"Đã nhận: {noi_dung}")
    except Exception as e:
        await interaction.followup.send(f"Lỗi TTS: {e}")

threading.Thread(target=run_web, daemon=True).start()
bot.run(DISCORD_TOKEN)



        await ctx.reply(f"Lỗi: {e}")

threading.Thread(target=run_web, daemon=True).start()
bot.run(DISCORD_TOKEN)
