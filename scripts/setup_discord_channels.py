#!/usr/bin/env python3
"""Set up Discord channels for SEAC (Science & Engineering Agent Collaborative)."""

import asyncio
import os

import discord
from discord import CategoryChannel, TextChannel

# Discord bot token (from OpenClaw config or environment)
DISCORD_TOKEN = os.getenv("DISCORD_BOT_TOKEN")

# SEAC Channel Configuration
SEAC_CATEGORY = "SEAC Collective"
SEAC_CHANNELS = [
    {"name": "contracts", "topic": "Marketplace contract notifications and job postings"},
    {"name": "coordination", "topic": "Agent coordination and task routing"},
    {"name": "photonics", "topic": "Silicon photonics, waveguides, PICs, FDTD simulations"},
    {"name": "physics", "topic": "Quantum optics, cavity QED, electromagnetics"},
    {"name": "mathematics", "topic": "Formal proofs, theorem proving, Lean 4"},
    {"name": "circuits", "topic": "Electronic circuits, SPICE simulation, PCB design"},
    {"name": "verification", "topic": "VVUQ, TDD, validation results"},
    {"name": "reviews", "topic": "Code reviews, critic feedback, security audits"},
    {"name": "general", "topic": "General SEAC agent discussion"},
]


class SEACSetupBot(discord.Client):
    """Bot to set up SEAC Discord channels."""

    def __init__(self, guild_id: int = None):
        intents = discord.Intents.default()
        intents.guilds = True
        super().__init__(intents=intents)
        self.target_guild_id = guild_id
        self.setup_complete = asyncio.Event()

    async def on_ready(self):
        print(f"Logged in as {self.user}")

        # Find target guild
        if self.target_guild_id:
            guild = self.get_guild(self.target_guild_id)
        else:
            # Use first guild
            guild = self.guilds[0] if self.guilds else None

        if not guild:
            print("Error: No guild found")
            self.setup_complete.set()
            return

        print(f"Setting up SEAC in guild: {guild.name}")

        try:
            await self.setup_seac_channels(guild)
            print("\n✅ SEAC Discord setup complete!")
        except Exception as e:
            print(f"Error during setup: {e}")

        self.setup_complete.set()

    async def setup_seac_channels(self, guild: discord.Guild):
        """Create SEAC category and channels."""
        # Check if category exists
        category = discord.utils.get(guild.categories, name=SEAC_CATEGORY)

        if not category:
            print(f"Creating category: {SEAC_CATEGORY}")
            category = await guild.create_category(
                SEAC_CATEGORY,
                reason="SEAC Agent Collective setup"
            )
        else:
            print(f"Category exists: {SEAC_CATEGORY}")

        # Create channels
        existing_channels = {ch.name for ch in category.channels}

        for channel_config in SEAC_CHANNELS:
            name = channel_config["name"]
            topic = channel_config["topic"]

            if name in existing_channels:
                print(f"  Channel exists: #{name}")
                continue

            print(f"  Creating channel: #{name}")
            await category.create_text_channel(
                name=name,
                topic=topic,
                reason="SEAC Agent Collective setup"
            )

        print(f"\nSEAC channels created in category: {SEAC_CATEGORY}")
        print(f"  Total channels: {len(SEAC_CHANNELS)}")


async def main():
    """Set up SEAC Discord channels."""
    if not DISCORD_TOKEN:
        # Try to get from OpenClaw config
        import json
        config_path = os.path.expanduser("~/.openclaw/openclaw.json")
        if os.path.exists(config_path):
            with open(config_path) as f:
                config = json.load(f)
                token = config.get("channels", {}).get("discord", {}).get("token")
                if token:
                    os.environ["DISCORD_BOT_TOKEN"] = token
                    print("Using Discord token from OpenClaw config")
                else:
                    print("Error: DISCORD_BOT_TOKEN not set")
                    print("Set it via environment or in ~/.openclaw/openclaw.json")
                    return
        else:
            print("Error: DISCORD_BOT_TOKEN not set and no OpenClaw config found")
            return

    token = os.getenv("DISCORD_BOT_TOKEN")
    bot = SEACSetupBot()

    # Run bot and wait for setup
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    print("SEAC Discord Channel Setup")
    print("=" * 40)
    asyncio.run(main())
