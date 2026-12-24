import io
import json
import os
import time
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0"))
BOT_NAME = "claude = life"
DATA_FILE = Path("whitelist.json")
SCRIPT_FILE = Path("script.txt")
REINSTALL_FILE = Path("reinstall.txt")
RESET_COOLDOWN = 24 * 60 * 60


def load() -> dict:
    if DATA_FILE.exists():
        data = json.loads(DATA_FILE.read_text())
    else:
        data = {}
    data.setdefault("roles", [])
    data.setdefault("users", [])
    data.setdefault("resets", {})
    return data


def save(data: dict) -> None:
    DATA_FILE.write_text(json.dumps(data, indent=2))


def is_whitelisted(member: discord.abc.User) -> bool:
    if not isinstance(member, discord.Member):
        return False
    data = load()
    if member.id in data["users"]:
        return True
    return any(role.id in data["roles"] for role in member.roles)


async def deliver(interaction: discord.Interaction, path: Path, label: str) -> None:
    # ephemeral = only the person who pressed the button can see it
    if not is_whitelisted(interaction.user):
        await interaction.response.send_message("you are not whitelisted for this, ask staff for the role", ephemeral=True)
        return
    text = path.read_text().strip()
    if len(text) <= 1900:
        await interaction.response.send_message(f"**{label}**\n```lua\n{text}\n```", ephemeral=True)
    else:
        file = discord.File(io.BytesIO(text.encode()), filename=path.stem + ".lua")
        await interaction.response.send_message(f"**{label}**", file=file, ephemeral=True)


class Panel(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Get script", style=discord.ButtonStyle.success, custom_id="life:get")
    async def get_script(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await deliver(interaction, SCRIPT_FILE, "your script")

    @discord.ui.button(label="Update Role", style=discord.ButtonStyle.secondary, custom_id="life:role")
    async def update_role(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if is_whitelisted(interaction.user):
            await interaction.response.send_message("you are whitelisted, Get script will work for you", ephemeral=True)
        else:
            await interaction.response.send_message("you are not whitelisted yet. get the role from staff, then press this again", ephemeral=True)

    @discord.ui.button(label="Reset Hwid", style=discord.ButtonStyle.secondary, custom_id="life:hwid")
    async def reset_hwid(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not is_whitelisted(interaction.user):
            await interaction.response.send_message("you are not whitelisted for this", ephemeral=True)
            return
        data = load()
        last = data["resets"].get(str(interaction.user.id), 0)
        wait = RESET_COOLDOWN - (time.time() - last)
        if wait > 0:
            await interaction.response.send_message(f"you can ask for another reset in {int(wait // 3600)}h {int(wait % 3600 // 60)}m", ephemeral=True)
            return
        data["resets"][str(interaction.user.id)] = time.time()
        save(data)
        channel = interaction.client.get_channel(LOG_CHANNEL_ID) if LOG_CHANNEL_ID else None
        if channel:
            await channel.send(f"hwid reset requested by {interaction.user.mention} ({interaction.user.id})")
        await interaction.response.send_message("reset request sent to staff", ephemeral=True)

    @discord.ui.button(label="Reinstall Script", style=discord.ButtonStyle.danger, custom_id="life:reinstall")
    async def reinstall(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await deliver(interaction, REINSTALL_FILE, "reinstall script")


class LifeBot(commands.Bot):
    def __init__(self) -> None:
        super().__init__(command_prefix="!", intents=discord.Intents.default())

    async def setup_hook(self) -> None:
        self.add_view(Panel())  # keeps the buttons working after a restart
        await self.tree.sync()

    async def on_ready(self) -> None:
        await self.change_presence(activity=discord.Game(name=BOT_NAME))
        print(f"logged in as {self.user}")


bot = LifeBot()


def staff_only(interaction: discord.Interaction) -> bool:
    return isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.manage_guild


@bot.tree.command(name="panel", description="post the script panel in this channel")
@app_commands.default_permissions(manage_guild=True)
@app_commands.guild_only()
async def panel(interaction: discord.Interaction) -> None:
    if not staff_only(interaction):
        await interaction.response.send_message("staff only", ephemeral=True)
        return
    embed = discord.Embed(title="script panel", color=0x2B2D31)
    embed.description = (
        "**Get script** gives you the script\n"
        "**Update Role** checks your whitelist\n"
        "**Reset Hwid** asks staff to reset your hwid\n"
        "**Reinstall Script** gives you the reinstall script\n\n"
        "only you can see what the buttons send"
    )
    embed.set_footer(text=BOT_NAME)
    await interaction.channel.send(embed=embed, view=Panel())
    await interaction.response.send_message("panel posted", ephemeral=True)


whitelist = app_commands.Group(
    name="whitelist",
    description="choose who can use Get script",
    default_permissions=discord.Permissions(manage_guild=True),
    guild_only=True,
)


async def guard(interaction: discord.Interaction) -> bool:
    if staff_only(interaction):
        return True
    await interaction.response.send_message("staff only", ephemeral=True)
    return False


@whitelist.command(name="addrole", description="let everyone with this role use the script")
async def add_role(interaction: discord.Interaction, role: discord.Role) -> None:
    if not await guard(interaction):
        return
    data = load()
    if role.id not in data["roles"]:
        data["roles"].append(role.id)
        save(data)
    await interaction.response.send_message(f"{role.mention} is whitelisted", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@whitelist.command(name="removerole", description="stop a role from using the script")
async def remove_role(interaction: discord.Interaction, role: discord.Role) -> None:
    if not await guard(interaction):
        return
    data = load()
    if role.id in data["roles"]:
        data["roles"].remove(role.id)
        save(data)
    await interaction.response.send_message(f"{role.mention} is no longer whitelisted", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@whitelist.command(name="adduser", description="let one person use the script")
async def add_user(interaction: discord.Interaction, user: discord.Member) -> None:
    if not await guard(interaction):
        return
    data = load()
    if user.id not in data["users"]:
        data["users"].append(user.id)
        save(data)
    await interaction.response.send_message(f"{user.mention} is whitelisted", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@whitelist.command(name="removeuser", description="stop one person from using the script")
async def remove_user(interaction: discord.Interaction, user: discord.Member) -> None:
    if not await guard(interaction):
        return
    data = load()
    if user.id in data["users"]:
        data["users"].remove(user.id)
        save(data)
    await interaction.response.send_message(f"{user.mention} is no longer whitelisted", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@whitelist.command(name="list", description="show the whitelist")
async def show(interaction: discord.Interaction) -> None:
    if not await guard(interaction):
        return
    data = load()
    roles = ", ".join(f"<@&{r}>" for r in data["roles"]) or "none"
    users = ", ".join(f"<@{u}>" for u in data["users"]) or "none"
    await interaction.response.send_message(f"roles: {roles}\nusers: {users}", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


bot.tree.add_command(whitelist)

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("put DISCORD_TOKEN in the .env file")
    bot.run(TOKEN)
