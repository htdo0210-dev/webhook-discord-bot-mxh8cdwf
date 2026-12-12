import os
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

@bot.event
async def on_ready():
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

bot.run(DISCORD_TOKEN)
