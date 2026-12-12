import os
import threading
import discord
from discord.ext import commands
from flask import Flask
from openai import OpenAI

app = Flask(__name__)


@app.route("/")
def home():
    return "Bot is running!"


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)


threading.Thread(target=run_web, daemon=True).start()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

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
IndentationError: expected an indented block after 'try' statement on line 42
        res = client.chat.completions.create(
            model="qwen/qwen3.8-27b",
            messages=[
                {"role": "system", "content": "Bạn là trợ lý AI thông minh và hài hước."},
                {"role": "user", "content": cau_hoi}
            ]
        )
```python
        try:
            res = client.chat.completions.create(
                model="qwen/qwen3.8-27b",
                messages=[
                    {"role": "system", "content": "Bạn là một trợ lý AI thông minh, hài hước và thân thiện. Hãy luôn trả lời bằng tiếng Việt tự nhiên."},
                    {"role": "user", "content": cau_hoi}
                ]
            )
        tra_loi = res.choices[0].message.content
        await ctx.send(tra_loi[:2000])
    except Exception as e:
        await ctx.send(f"Lỗi: `{type(e).__name__}: {e}`"[:2000])
bot.run(DISCORD_TOKEN.strip())

