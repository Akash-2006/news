import json
import os
import sys
from pathlib import Path

import discord
from discord.ui import Button, View
from dotenv import load_dotenv

from article_enrich import discord_news_body

load_dotenv()


def _news_json_path() -> Path:
    return Path(__file__).resolve().parent / "news.json"


def _resolve_discord_token() -> str:
    """Bot token from env; supports common keys and strips whitespace / wrapping quotes."""
    for key in ("DISCORD_BOT_TOKEN", "DISCORD_TOKEN", "TOKEN", "Token"):
        raw = os.getenv(key)
        if raw is None or not str(raw).strip():
            continue
        token = str(raw).strip().strip("'").strip('"')
        if token:
            return token
    print(
        "No Discord bot token found. Set one of: DISCORD_BOT_TOKEN, DISCORD_TOKEN, TOKEN, or Token.",
        file=sys.stderr,
    )
    sys.exit(1)


intents = discord.Intents.default()
intents.message_content = True

client = discord.Client(intents=intents)

# Discord allows at most 25 components (e.g. buttons) per View.
_MENU_LIMIT = 25
# Button label max length per API.
_BUTTON_LABEL_MAX = 80


def _show_in_menu(item: dict) -> bool:
    """Hide rows that explicitly failed URL fetch / summarization during AI sync (see enrichment_ok)."""
    return item.get("enrichment_ok") is not False


def get_menu_news() -> list[dict]:
    return [n for n in get_news() if _show_in_menu(n)]


class MyView(View):
    def __init__(self, items: list | None = None):
        super().__init__(timeout=None)
        news_list = (items if items is not None else get_menu_news())[:_MENU_LIMIT]

        for news in news_list:
            raw_title = news.get("title") or "Untitled"
            label = raw_title[:_BUTTON_LABEL_MAX] if len(raw_title) > _BUTTON_LABEL_MAX else raw_title
            button = Button(label=label, style=discord.ButtonStyle.primary)
            button.callback = lambda interaction, news=news: self.option1(interaction, news)
            self.add_item(button)

    async def option1(self, interaction: discord.Interaction, news: dict):
        title = (news.get("title") or "News")[:256]
        url = news.get("url") if isinstance(news.get("url"), str) else None
        description = discord_news_body(news.get("content") or "")
        embed = discord.Embed(title=title, url=url, description=description)
        await interaction.response.send_message(embed=embed, ephemeral=True)

@client.event
async def on_ready():
    print(f'✅ Logged in as {client.user}')

@client.event
async def on_message(message):
    if message.author == client.user:
        return

    if message.content == "$menu":
        menu_pool = get_menu_news()
        if not menu_pool:
            await message.channel.send(
                "No stories to show (everything that ran through AI sync failed, or `news.json` is empty)."
            )
            return
        menu_items = menu_pool[:_MENU_LIMIT]
        total = len(menu_pool)
        shown = len(menu_items)
        if total > shown:
            header = f"👉 Choose a story — **{shown}** of **{total}** (Discord max {_MENU_LIMIT} buttons)."
        else:
            header = f"👉 **{shown}** stor{'ies' if shown != 1 else 'y'}."
        await message.channel.send(header, view=MyView(menu_items))

def get_news():
    path = _news_json_path()
    with path.open(encoding="utf-8") as f:
        news_data = json.load(f)
    return list(news_data.get("news") or [])

client.run(_resolve_discord_token())