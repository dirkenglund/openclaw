#!/usr/bin/env python3
"""
Simple Discord Gateway for SEAC agents.
Provides HTTP API for agents to post messages to Discord channels.
"""

import asyncio
import os
import json
from aiohttp import web
import discord
from discord import TextChannel

# Configuration
DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
GATEWAY_PORT = int(os.getenv("GATEWAY_PORT", "18800"))
GATEWAY_TOKEN = os.getenv("OPENCLAW_GATEWAY_TOKEN")

# Load token from file if not in env
if not GATEWAY_TOKEN:
    token_file = os.path.expanduser("~/.openclaw/.gateway-token")
    if os.path.exists(token_file):
        with open(token_file) as f:
            GATEWAY_TOKEN = f.read().strip()

# Discord client
intents = discord.Intents.default()
intents.guilds = True
intents.messages = True
client = discord.Client(intents=intents)

# Channel cache
channel_cache: dict[str, TextChannel] = {}


def find_channel(name: str) -> TextChannel | None:
    """Find channel by name (with or without #)."""
    name = name.lstrip("#").lower()

    # Check cache
    if name in channel_cache:
        return channel_cache[name]

    # Search all guilds
    for guild in client.guilds:
        for channel in guild.text_channels:
            if channel.name.lower() == name:
                channel_cache[name] = channel
                return channel
    return None


async def handle_send(request: web.Request) -> web.Response:
    """Handle POST /api/discord/send"""
    # Check auth
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer ") or auth[7:] != GATEWAY_TOKEN:
        return web.json_response({"error": "Unauthorized"}, status=401)

    try:
        data = await request.json()
        channel_name = data.get("channel", "#general")
        message = data.get("message", "")

        if not message:
            return web.json_response({"error": "No message provided"}, status=400)

        channel = find_channel(channel_name)
        if not channel:
            return web.json_response(
                {"error": f"Channel {channel_name} not found"},
                status=404
            )

        await channel.send(message)
        print(f"[Discord] Sent to #{channel.name}: {message[:50]}...")
        return web.json_response({"status": "sent", "channel": channel.name})

    except Exception as e:
        print(f"[Discord] Error: {e}")
        return web.json_response({"error": str(e)}, status=500)


async def handle_health(request: web.Request) -> web.Response:
    """Health check endpoint."""
    return web.json_response({
        "status": "healthy",
        "discord_connected": client.is_ready(),
        "guilds": len(client.guilds) if client.is_ready() else 0
    })


async def handle_channels(request: web.Request) -> web.Response:
    """List available channels."""
    channels = []
    for guild in client.guilds:
        for channel in guild.text_channels:
            channels.append({
                "guild": guild.name,
                "name": f"#{channel.name}",
                "id": channel.id
            })
    return web.json_response({"channels": channels})


async def start_web_server():
    """Start the HTTP server."""
    app = web.Application()
    app.router.add_post("/api/discord/send", handle_send)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/discord/channels", handle_channels)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", GATEWAY_PORT)
    await site.start()
    print(f"🌐 Gateway listening on http://0.0.0.0:{GATEWAY_PORT}")


@client.event
async def on_ready():
    print(f"🤖 Discord bot logged in as {client.user}")
    print(f"   Guilds: {[g.name for g in client.guilds]}")

    # List SEAC channels
    for guild in client.guilds:
        seac_channels = [c.name for c in guild.text_channels if "seac" in c.category.name.lower()] if any(c.category and "seac" in c.category.name.lower() for c in guild.text_channels if c.category) else []
        if seac_channels:
            print(f"   SEAC channels in {guild.name}: {seac_channels}")

    # Start web server
    await start_web_server()
    print("✅ SEAC Discord Gateway ready!")


async def main():
    if not DISCORD_TOKEN:
        # Try to load from OpenClaw config
        config_path = os.path.expanduser("~/.openclaw/openclaw.json")
        if os.path.exists(config_path):
            with open(config_path) as f:
                config = json.load(f)
                token = config.get("channels", {}).get("discord", {}).get("token")
                if token:
                    os.environ["DISCORD_BOT_TOKEN"] = token
                    print("Using Discord token from OpenClaw config")

        if not os.getenv("DISCORD_BOT_TOKEN"):
            print("Error: DISCORD_BOT_TOKEN not set")
            print("Set via environment or ~/.openclaw/openclaw.json")
            return

    token = os.getenv("DISCORD_BOT_TOKEN", DISCORD_TOKEN)
    await client.start(token)


if __name__ == "__main__":
    print("🚀 Starting SEAC Discord Gateway")
    print("=" * 40)
    asyncio.run(main())
