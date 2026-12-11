import discord
from discord.ext import commands
from openai import OpenAI

DISCORD_TOKEN = "TOKEN_BOT_DISCORD"
OPENAI_API_KEY = "API_KEY_AI"
OPENAI_BASE_URL = "https://api.openai.com/v1"

client = OpenAI(api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    print(f"Bot da online: {bot.user}")

@bot.command()
async def ask(ctx, *, cau_hoi: str):
    await ctx.typing()
    res = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "Bạn là trợ lý AI thông minh và hài hước."},
            {"role": "user", "content": cau_hoi},
        ],
    )
    tra_loi = res.choices[0].message.content
    await ctx.send(tra_loi[:2000])
bot.run("MTU4MDQ5NTM5NzcxNjEwMzM2MA.GZfFro.-Chg9y7j6s-TSrojTnygb5patBU2kjnWVNozvc")
