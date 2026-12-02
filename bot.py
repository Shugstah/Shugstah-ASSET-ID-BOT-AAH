import os
import re
import io
from datetime import datetime

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")

ASSET_TYPES = {
    1: "Image", 2: "T-Shirt", 3: "Audio", 4: "Mesh",
    5: "Lua", 8: "Hat", 9: "Place", 10: "Model",
    11: "Shirt", 12: "Pants", 13: "Decal", 17: "Head",
    18: "Face", 19: "Gear", 24: "Animation", 38: "Plugin",
}

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


def display_date(value):
    if not value:
        return "Unknown"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except (TypeError, ValueError):
        return "Unknown"


async def fetch_json(session, url):
    try:
        async with session.get(url) as response:
            if response.status != 200:
                return None
            return await response.json()
    except (aiohttp.ClientError, TimeoutError):
        return None


async def get_thumbnail(session, asset_id):
    url = (
        "https://thumbnails.roblox.com/v1/assets"
        f"?assetIds={asset_id}&size=420x420&format=Png&isCircular=false"
    )
    data = await fetch_json(session, url)
    if not data or not data.get("data"):
        return None

    image_url = data["data"][0].get("imageUrl")
    if not image_url:
        return None

    try:
        async with session.get(image_url) as response:
            if response.status != 200:
                return None
            content = await response.read()
            return discord.File(
                io.BytesIO(content),
                filename="roblox_asset_preview.png"
            )
    except (aiohttp.ClientError, TimeoutError):
        return None


@bot.event
async def on_ready():
    try:
        synced = await bot.tree.sync()
        print(f"Signed in as {bot.user}; synced {len(synced)} command(s).")
    except Exception as exc:
        print(f"Command sync failed: {exc}")


@bot.tree.command(name="rs", description="Look up a Roblox asset by ID or URL")
@app_commands.describe(query="Roblox asset ID or Roblox asset URL")
async def rs(interaction: discord.Interaction, query: str):
    match = re.search(r"(?:\d{5,})", query)
    if not match:
        await interaction.response.send_message(
            "Please enter a Roblox asset ID or a URL containing one.",
            ephemeral=True
        )
        return

    asset_id = match.group(0)
    await interaction.response.defer(thinking=True)

    timeout = aiohttp.ClientTimeout(total=20)
    headers = {"User-Agent": "RbxSocietyDiscordBot/1.0"}

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        details_url = f"https://economy.roblox.com/v2/assets/{asset_id}/details"
        data = await fetch_json(session, details_url)

        if not data:
            await interaction.followup.send(
                "I couldn't retrieve that asset. It may be unavailable, "
                "restricted, or Roblox may be limiting the request."
            )
            return

        name = data.get("Name") or "Unknown"
        creator = data.get("Creator") or {}
        creator_name = creator.get("Name") or "Unknown"
        creator_id = creator.get("Id")
        creator_type = creator.get("CreatorType", "")

        type_id = data.get("AssetTypeId")
        asset_type = ASSET_TYPES.get(type_id, "Unknown")

        price = data.get("PriceInRobux")
        price_text = "Free" if price in (None, 0) else f"{price:,} Robux"

        embed = discord.Embed(
            title=name[:256],
            color=discord.Color.from_rgb(25, 190, 235)
        )
        embed.add_field(name="Type", value=asset_type, inline=False)
        embed.add_field(name="ID", value=f"`{asset_id}`", inline=True)
        embed.add_field(name="Creator", value=creator_name[:1024], inline=True)
        embed.add_field(name="Created", value=display_date(data.get("Created")), inline=True)
        embed.add_field(name="Updated", value=display_date(data.get("Updated")), inline=True)
        embed.add_field(name="Price", value=price_text, inline=True)

        if creator_id:
            if creator_type == "Group":
                creator_url = f"https://www.roblox.com/communities/{creator_id}"
            else:
                creator_url = f"https://www.roblox.com/users/{creator_id}/profile"
            embed.add_field(
                name="Creator profile",
                value=f"[{creator_name}]({creator_url})",
                inline=False
            )

        embed.set_footer(text=f"RbxSociety | Asset {asset_id}")

        image_file = await get_thumbnail(session, asset_id)
        if image_file:
            embed.set_image(url="attachment://roblox_asset_preview.png")
            await interaction.followup.send(embed=embed, file=image_file)
        else:
            await interaction.followup.send(embed=embed)


if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN is missing. Put your bot token in the .env file."
    )

bot.run(TOKEN)
