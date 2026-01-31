import os
import discord
from discord.ext import commands
import aiohttp
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
XIVAPI_BASE_URL = "https://v2.xivapi.com"
XIVAPI_ICON_BASE = "https://v2.xivapi.com/api/asset"

# Set up bot with required intents
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


async def search_action(skill_name: str) -> dict | None:
    """Search XIVAPI v2 for an action by name."""
    params = {
        "query": f'Name~"{skill_name}"',
        "sheets": "Action",
        "fields": "Name,Icon,ClassJobCategory.Name,ClassJobLevel,ActionCategory.Name,Cast100ms,Recast100ms",
    }

    async with aiohttp.ClientSession() as session:
        async with session.get(f"{XIVAPI_BASE_URL}/api/search", params=params) as resp:
            if resp.status != 200:
                text = await resp.text()
                print(f"XIVAPI search failed with status {resp.status}: {text}")
                return None
            data = await resp.json()

            if data and data.get("results"):
                result = data["results"][0]
                # Return row_id along with fields for later lookups
                return {"row_id": result["row_id"], **result["fields"]}
            return None


async def get_action_transient(action_id: int) -> dict | None:
    """Get the ActionTransient data for full tooltip text."""
    params = {
        "fields": "Description",
    }

    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(f"{XIVAPI_BASE_URL}/api/sheet/ActionTransient/{action_id}", params=params) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
                return data.get("fields", {})
        except Exception as e:
            print(f"Error fetching ActionTransient: {e}")
            return None


def format_cast_time(cast_100ms: int) -> str:
    """Convert cast time from 100ms units to readable format."""
    if cast_100ms == 0:
        return "Instant"
    seconds = cast_100ms / 10
    return f"{seconds:.1f}s"


def format_recast_time(recast_100ms: int) -> str:
    """Convert recast time from 100ms units to readable format."""
    if recast_100ms == 0:
        return "None"
    seconds = recast_100ms / 10
    return f"{seconds:.1f}s"


def create_skill_embed(action: dict, transient: dict | None) -> discord.Embed:
    """Create a Discord embed for the skill."""
    name = action.get("Name", "Unknown")

    # v2 API returns Icon as an object with path/path_hr1
    icon_data = action.get("Icon", {})
    icon_url = None
    if isinstance(icon_data, dict) and icon_data.get("path_hr1"):
        icon_url = f"{XIVAPI_ICON_BASE}?path={icon_data['path_hr1']}&format=png"
    elif isinstance(icon_data, dict) and icon_data.get("path"):
        icon_url = f"{XIVAPI_ICON_BASE}?path={icon_data['path']}&format=png"

    # Use transient description if available
    description = ""
    if transient and transient.get("Description"):
        description = transient["Description"]

    # Clean up description (remove HTML-like tags if present)
    if description:
        description = description.replace("<br>", "\n").replace("<Emphasis>", "*").replace("</Emphasis>", "*")

    embed = discord.Embed(
        title=name,
        description=description or "No description available.",
        color=discord.Color.blue(),
    )

    if icon_url:
        embed.set_thumbnail(url=icon_url)

    # Add fields for additional info - v2 returns nested objects differently
    job_category = action.get("ClassJobCategory", {})
    if isinstance(job_category, dict) and job_category.get("Name"):
        embed.add_field(name="Jobs", value=job_category["Name"], inline=True)

    level = action.get("ClassJobLevel")
    if level and level > 0:
        embed.add_field(name="Level", value=str(level), inline=True)

    action_category = action.get("ActionCategory", {})
    if isinstance(action_category, dict) and action_category.get("Name"):
        embed.add_field(name="Type", value=action_category["Name"], inline=True)

    cast_time = action.get("Cast100ms", 0) or 0
    embed.add_field(name="Cast", value=format_cast_time(cast_time), inline=True)

    recast_time = action.get("Recast100ms", 0) or 0
    embed.add_field(name="Recast", value=format_recast_time(recast_time), inline=True)

    embed.set_footer(text="Data from XIVAPI")

    return embed


@bot.event
async def on_ready():
    print(f"{bot.user} is now online!")


@bot.event
async def on_message(message: discord.Message):
    # Ignore messages from the bot itself
    if message.author == bot.user:
        return

    # Debug: print all messages received
    print(f"Message received: '{message.content}' from {message.author}")
    print(f"Mentions: {message.mentions}")

    # Check if the bot was mentioned (either user mention or role mention with bot's name)
    bot_mentioned = bot.user in message.mentions

    # Also check if they mentioned a role that matches the bot's name (common Discord mixup)
    bot_id_in_content = f"<@{bot.user.id}>" in message.content or f"<@!{bot.user.id}>" in message.content

    if not bot_mentioned and not bot_id_in_content:
        print("Bot not mentioned, ignoring")
        return

    print("Bot was mentioned! Processing...")

    # Extract the skill name from the message (remove the mention)
    content = message.content
    for mention in message.mentions:
        content = content.replace(f"<@{mention.id}>", "").replace(f"<@!{mention.id}>", "")

    skill_name = content.strip()

    if not skill_name:
        await message.reply("Please provide a skill name! Example: `@bot Hard Slash`")
        return

    # Show typing indicator while searching
    async with message.channel.typing():
        action = await search_action(skill_name)

        if not action:
            await message.reply(f"Could not find a skill named **{skill_name}**. Try checking the spelling!")
            return

        # Get the transient data for full tooltip
        transient = await get_action_transient(action["row_id"])

        embed = create_skill_embed(action, transient)
        await message.reply(embed=embed)

    # Process other commands if needed
    await bot.process_commands(message)


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        print("Error: DISCORD_BOT_TOKEN not found in environment variables!")
        print("Please create a .env file with your bot token. See .env.example")
        exit(1)

    bot.run(DISCORD_TOKEN)
