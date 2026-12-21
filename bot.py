import os
import secrets
import string
import logging
import asyncio
from urllib.parse import urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
PTERO_URL = os.getenv("PTERO_URL", "https://test.titancloud.bond").strip().rstrip("/")
PTERO_API_KEY = os.getenv("PTERO_API_KEY", "").strip()
ADMIN_ROLE_ID = int(os.getenv("ADMIN_ROLE_ID", "1583728724602527811") or 0)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("orvix-user-manager")

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


def is_admin(interaction: discord.Interaction) -> bool:
    perms = getattr(interaction.user, "guild_permissions", None)
    if perms and (perms.administrator or perms.manage_guild):
        return True
    if ADMIN_ROLE_ID and isinstance(interaction.user, discord.Member):
        return any(role.id == ADMIN_ROLE_ID for role in interaction.user.roles)
    return False


def validate_config():
    parsed = urlparse(PTERO_URL)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise RuntimeError("PTERO_URL is invalid.")
    if not PTERO_API_KEY.startswith("ptla_"):
        raise RuntimeError("PTERO_API_KEY is missing or invalid. Add a newly generated Application API key.")
    if not DISCORD_TOKEN:
        raise RuntimeError("DISCORD_TOKEN is missing.")


def make_password(length: int = 22) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%_-"
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in password) and any(c.isupper() for c in password)
                and any(c.isdigit() for c in password)):
            return password


async def ptero_create_user(payload: dict) -> dict:
    url = f"{PTERO_URL}/api/application/users"
    headers = {
        "Authorization": f"Bearer {PTERO_API_KEY}",
        "Accept": "Application/vnd.pterodactyl.v1+json",
        "Content-Type": "application/json",
    }
    timeout = aiohttp.ClientTimeout(total=40)
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.post(url, json=payload) as response:
            raw = await response.text()
            try:
                data = await response.json(content_type=None) if raw else {}
            except Exception:
                data = {"raw": raw[:600]}

            if not 200 <= response.status < 300:
                errors = data.get("errors", []) if isinstance(data, dict) else []
                details = []
                for item in errors:
                    if isinstance(item, dict):
                        detail = item.get("detail") or item.get("code")
                        if detail:
                            details.append(str(detail))
                message = "; ".join(details) if details else str(data)[:700]
                raise RuntimeError(f"HTTP {response.status}: {message}")

            return data.get("attributes", {}) if isinstance(data, dict) else {}


class CreateUserModal(discord.ui.Modal, title="Create customer panel account"):
    email = discord.ui.TextInput(
        label="Customer email",
        placeholder="customer@example.com",
        max_length=190,
    )
    username = discord.ui.TextInput(
        label="Panel username",
        placeholder="customer01",
        max_length=32,
    )
    first_name = discord.ui.TextInput(label="First name", max_length=191)
    last_name = discord.ui.TextInput(label="Last name", max_length=191)
    discord_id = discord.ui.TextInput(
        label="Customer Discord User ID",
        placeholder="123456789012345678",
        max_length=25,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if not is_admin(interaction):
            return await interaction.response.send_message(
                "You do not have permission to create panel users.", ephemeral=True
            )

        await interaction.response.defer(ephemeral=True, thinking=True)

        try:
            customer_discord_id = int(self.discord_id.value.strip())
            if customer_discord_id <= 0:
                raise ValueError("Enter a valid customer Discord user ID.")

            password = make_password()
            payload = {
                "email": self.email.value.strip(),
                "username": self.username.value.strip(),
                "first_name": self.first_name.value.strip(),
                "last_name": self.last_name.value.strip(),
                "password": password,
                "root_admin": False,
            }

            user = await ptero_create_user(payload)
            panel_user_id = user.get("id", "N/A")

            dm_message = (
                "**Welcome to OrvixNodes! Your panel account has been created.**\n\n"
                f"**Panel Login:** {PTERO_URL}\n"
                f"**Username:** `{payload['username']}`\n"
                f"**Email:** `{payload['email']}`\n"
                f"**Temporary Password:** `{password}`\n\n"
                "You can log in to the panel using the details above. "
                "Please change your password after your first login.\n\n"
                "If you would like to purchase or get a server, please create a support ticket "
                "in our Discord server and our team will assist you.\n\n"
                "**Bot Made by Mehedi**"
            )

            try:
                customer = await bot.fetch_user(customer_discord_id)
                await customer.send(dm_message)
                dm_status = "✅ Customer account created and login details sent by DM."
            except discord.Forbidden:
                dm_status = (
                    "⚠️ Customer account created, but Discord could not DM the customer "
                    "because their privacy settings block messages."
                )
            except discord.HTTPException as exc:
                dm_status = (
                    "⚠️ Customer account created, but the DM failed "
                    f"(Discord error {exc.status})."
                )

            await interaction.followup.send(
                f"{dm_status}\n"
                f"Panel user ID: `{panel_user_id}`\n"
                f"Username: `{payload['username']}`",
                ephemeral=True,
            )

        except ValueError as exc:
            await interaction.followup.send(f"❌ {exc}", ephemeral=True)
        except Exception as exc:
            log.exception("User creation failed")
            await interaction.followup.send(
                f"❌ Could not create the panel user: `{str(exc)[:1200]}`",
                ephemeral=True,
            )


async def ptero_get(path: str) -> dict:
    """GET a Pterodactyl Application API endpoint and return JSON."""
    url = f"{PTERO_URL}{path}"
    headers = {
        "Authorization": f"Bearer {PTERO_API_KEY}",
        "Accept": "Application/vnd.pterodactyl.v1+json",
    }
    timeout = aiohttp.ClientTimeout(total=40)
    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        async with session.get(url) as response:
            raw = await response.text()
            try:
                data = await response.json(content_type=None) if raw else {}
            except Exception:
                data = {"raw": raw[:500]}
            if not 200 <= response.status < 300:
                raise RuntimeError(f"HTTP {response.status} at {path}: {str(data)[:500]}")
            if not isinstance(data, dict):
                raise RuntimeError(f"Unexpected response from {path}")
            return data


async def fetch_all_pages(endpoint: str) -> list:
    """Read paginated Application API data, capped to avoid runaway requests."""
    results = []
    page = 1
    while page <= 50:
        separator = "&" if "?" in endpoint else "?"
        data = await ptero_get(f"{endpoint}{separator}per_page=100&page={page}")
        rows = data.get("data", [])
        if not isinstance(rows, list):
            raise RuntimeError(f"Unexpected data format from {endpoint}")
        results.extend(rows)
        pagination = (data.get("meta") or {}).get("pagination") or {}
        total_pages = pagination.get("total_pages")
        if total_pages is not None:
            if page >= int(total_pages):
                break
        elif len(rows) < 100:
            break
        page += 1
    return results


@bot.tree.command(name="activity", description="Show OrvixNodes panel activity and capacity")
async def activity(interaction: discord.Interaction):
    if not is_admin(interaction):
        return await interaction.response.send_message(
            "❌ Admin permission required.", ephemeral=True
        )
    try:
        validate_config()
    except Exception as exc:
        return await interaction.response.send_message(
            f"❌ Configuration error: `{str(exc)[:900]}`", ephemeral=True
        )

    await interaction.response.defer(ephemeral=True, thinking=True)

    results = {}
    errors = {}

    async def safe_fetch(label, endpoint):
        try:
            results[label] = await fetch_all_pages(endpoint)
        except Exception as exc:
            errors[label] = str(exc)[:350]

    await asyncio.gather(
        safe_fetch("nodes", "/api/application/nodes"),
        safe_fetch("servers", "/api/application/servers"),
        safe_fetch("users", "/api/application/users"),
    )

    nodes = results.get("nodes", [])
    servers = results.get("servers", [])
    users = results.get("users", [])

    # Node disk values are configured capacity (MB). Estimate remaining capacity
    # by subtracting the disk limits of servers assigned to each node.
    node_total_disk_mb = 0
    node_used_disk_mb = 0
    disk_known = False

    for node_row in nodes:
        attrs = node_row.get("attributes", {}) or {}
        try:
            capacity = int(attrs.get("disk", 0) or 0)
            if capacity > 0:
                disk_known = True
                node_total_disk_mb += capacity
        except (TypeError, ValueError):
            pass

    used_by_node = {}
    for server_row in servers:
        attrs = server_row.get("attributes", {}) or {}
        limits = attrs.get("limits", {}) or {}
        try:
            disk_mb = int(limits.get("disk", 0) or 0)
            node_id = attrs.get("node")
            if node_id is not None:
                used_by_node[int(node_id)] = used_by_node.get(int(node_id), 0) + disk_mb
        except (TypeError, ValueError):
            pass

    for node_row in nodes:
        attrs = node_row.get("attributes", {}) or {}
        try:
            node_id = int(attrs.get("id"))
            node_used_disk_mb += used_by_node.get(node_id, 0)
        except (TypeError, ValueError):
            pass

    if disk_known:
        remaining_mb = max(0, node_total_disk_mb - node_used_disk_mb)
        remaining_gb = remaining_mb / 1024
        total_gb = node_total_disk_mb / 1024
        used_gb = node_used_disk_mb / 1024
        disk_line = (
            f"**Node disk capacity:** {total_gb:.2f} GB\n"
            f"**Server disk allocated:** {used_gb:.2f} GB\n"
            f"**Estimated disk remaining:** {remaining_gb:.2f} GB"
        )
        disk_note = "\n*Disk remaining is an estimate from node capacity minus server disk limits; it is not live VPS filesystem free space.*"
    else:
        disk_line = "**Disk capacity:** Not available from the Nodes API."
        disk_note = ""

    lines = [
        "## OrvixNodes Panel Activity",
        f"**Nodes:** {len(nodes) if 'nodes' in results else 'Unavailable'}",
        f"**Total servers:** {len(servers) if 'servers' in results else 'Unavailable'}",
        f"**Total users:** {len(users) if 'users' in results else 'Unavailable'}",
        disk_line + disk_note,
    ]

    if errors:
        lines.append("\n**API endpoint issues:**")
        for label, message in errors.items():
            lines.append(f"• `{label}`: `{message[:250]}`")

    lines.append("\n*Bot Made by Mehedi*")
    embed = discord.Embed(
        title="OrvixNodes Activity",
        description="\n".join(lines),
        color=discord.Color.blurple(),
    )
    await interaction.followup.send(embed=embed, ephemeral=True)


@bot.event
async def on_ready():
    try:
        synced = await bot.tree.sync()
        log.info("Logged in as %s; synced %s slash command(s)", bot.user, len(synced))
    except Exception:
        log.exception("Slash command sync failed")


@bot.tree.command(name="create-user", description="Create a customer Pterodactyl panel account")
async def create_user(interaction: discord.Interaction):
    if not is_admin(interaction):
        return await interaction.response.send_message(
            "❌ Admin permission required.", ephemeral=True
        )
    try:
        validate_config()
    except Exception as exc:
        return await interaction.response.send_message(
            f"❌ Configuration error: `{str(exc)[:900]}`", ephemeral=True
        )
    await interaction.response.send_modal(CreateUserModal())


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        raise SystemExit("DISCORD_TOKEN missing in .env.")
    bot.run(DISCORD_TOKEN)
