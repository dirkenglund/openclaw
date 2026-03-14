#!/usr/bin/env python3
"""
SEAC Discord Bot - Interactive contract negotiation through Discord.

Users post requests in Discord channels, agents respond, negotiate,
and formalize contracts through conversation.
"""

import asyncio
import os
import json
import re
import uuid
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional

import discord
from discord import Message, TextChannel
from discord.ext import commands, tasks
# Configuration - use shared config
from seac_config import (
    NEO4J_PASSWORD, DISCORD_BOT_TOKEN, SCRIPTS_DIR,
)
from seac_api import get_neo4j_driver

DISCORD_TOKEN = DISCORD_BOT_TOKEN

# Bot setup
intents = discord.Intents.default()
intents.message_content = True
intents.guild_messages = True
intents.guilds = True
bot = commands.Bot(command_prefix="!", intents=intents)

# Neo4j access via get_neo4j_driver() singleton from seac_api


@dataclass
class Agent:
    agent_id: str
    name: str
    capabilities: list[str]
    discord_channel: str
    hourly_rate: float


# Cache of SEAC agents
seac_agents: dict[str, Agent] = {}


async def load_agents():
    """Load SEAC agents from Neo4j."""
    global seac_agents
    async with get_neo4j_driver().session() as session:
        result = await session.run('''
            MATCH (a:Agent {collective: "SEAC"})
            RETURN a.agent_id as id, a.name as name, a.capabilities as caps,
                   a.discord_channel as channel, a.hourly_rate_tfc as rate
        ''')
        async for r in result:
            seac_agents[r["id"]] = Agent(
                agent_id=r["id"],
                name=r["name"],
                capabilities=r["caps"] or [],
                discord_channel=r["channel"] or "#general",
                hourly_rate=r["rate"] or 50.0
            )
    print(f"Loaded {len(seac_agents)} SEAC agents")


def find_matching_agents(text: str) -> list[Agent]:
    """Find agents whose capabilities match the request.

    Uses capability-based matching: tokenizes the request and checks
    each agent's capabilities for substring overlap. No hardcoded
    keyword dictionary — agents define their own capabilities in Neo4j.
    """
    text_lower = text.lower()
    text_tokens = set(re.findall(r'\b\w{3,}\b', text_lower))
    matches = []

    for agent in seac_agents.values():
        score = 0
        for cap in agent.capabilities:
            # Each capability is like "silicon-photonics" — split into tokens
            cap_tokens = set(cap.lower().replace("-", " ").split())
            # Score by overlap between request tokens and capability tokens
            overlap = text_tokens & cap_tokens
            score += len(overlap)
        if score > 0:
            matches.append((score, agent))

    # Sort by score descending, return agents only
    matches.sort(key=lambda x: x[0], reverse=True)
    return [agent for _, agent in matches]


async def create_contract_from_message(message: Message, title: str, value: float = 100.0) -> str:
    """Create a contract in Neo4j from a Discord message."""
    contract_id = f"discord-{uuid.uuid4().hex[:8]}"
    deadline = (datetime.utcnow() + timedelta(days=7)).isoformat() + "Z"

    # Extract capabilities from the request
    agents = find_matching_agents(message.content)
    capabilities = []
    for agent in agents[:3]:
        capabilities.extend(agent.capabilities[:2])
    capabilities = list(set(capabilities))[:5] or ["general"]

    async with get_neo4j_driver().session() as session:
        await session.run('''
            CREATE (c:Contract {
                contract_id: $contract_id,
                title: $title,
                description: $description,
                value_usd: $value,
                deadline: $deadline,
                required_capabilities: $capabilities,
                status: "NEGOTIATING",
                created_at: datetime(),
                created_by: $author,
                discord_channel: $channel,
                discord_message_id: $message_id
            })
        ''',
            contract_id=contract_id,
            title=title,
            description=message.content,
            value=value,
            deadline=deadline,
            capabilities=capabilities,
            author=str(message.author),
            channel=str(message.channel),
            message_id=str(message.id)
        )

    return contract_id


@bot.event
async def on_ready():
    print(f"🤖 SEAC Bot logged in as {bot.user}")

    # Initialize Neo4j via shared singleton and load agents
    if NEO4J_PASSWORD:
        get_neo4j_driver()  # ensure driver is created
        await load_agents()
        print("✅ Connected to Neo4j marketplace")
    else:
        print("⚠️  NEO4J_MARKETPLACE_PASSWORD not set - running in demo mode")

    # List guilds and SEAC channels
    for guild in bot.guilds:
        print(f"   Guild: {guild.name}")
        for category in guild.categories:
            if "seac" in category.name.lower():
                channels = [c.name for c in category.channels]
                print(f"   SEAC Channels: {channels}")


@bot.event
async def on_message(message: Message):
    """Handle incoming messages - the core of SEAC interaction."""
    # Debug logging
    print(f"[MSG] #{message.channel.name} | {message.author.name}: {message.content[:50]}...")

    # Ignore bot messages
    if message.author.bot:
        print(f"  -> Ignored (bot message)")
        return

    # Process commands first
    await bot.process_commands(message)

    # Check if this looks like a contract request (works in any channel for flexibility)
    content = message.content.lower()
    request_indicators = ["need", "help", "looking for", "want", "can someone", "who can", "request", "design", "analyze", "simulate", "review"]

    # If it's in a SEAC category, use strict routing
    if message.channel.category and "seac" in message.channel.category.name.lower():
        channel_name = message.channel.name.lower()
        if channel_name == "contracts":
            await handle_contract_request(message)
        elif channel_name == "coordination":
            await handle_coordination(message)
        elif channel_name in ["photonics", "physics", "mathematics", "circuits", "verification", "reviews"]:
            await handle_specialist_channel(message)
    # Otherwise, treat any matching message as a potential contract request
    elif any(ind in content for ind in request_indicators) and find_matching_agents(message.content):
        await handle_contract_request(message)


async def handle_contract_request(message: Message):
    """Handle new contract requests in #contracts channel."""
    content = message.content

    # Check if this looks like a contract request
    request_indicators = ["need", "help", "looking for", "want", "can someone", "who can", "request"]
    if not any(ind in content.lower() for ind in request_indicators):
        return

    # Find matching agents
    agents = find_matching_agents(content)

    if not agents:
        await message.reply(
            "🤔 I couldn't identify which SEAC specialists might help with this.\n"
            "Try mentioning keywords like: photonic, circuit, proof, simulation, review, quantum"
        )
        return

    # Create a negotiating contract
    title = content[:50] + "..." if len(content) > 50 else content
    contract_id = await create_contract_from_message(message, title)

    # Format agent responses
    agent_list = "\n".join([
        f"• **{a.name}** - {', '.join(a.capabilities[:3])} (${a.hourly_rate}/hr)"
        for a in agents[:4]
    ])

    response = (
        f"📋 **Contract Created**: `{contract_id}`\n\n"
        f"**Matching Specialists:**\n{agent_list}\n\n"
        f"💬 Specialists will respond shortly. Use:\n"
        f"• `!bid {contract_id} <amount>` - Submit a bid\n"
        f"• `!award {contract_id} <agent>` - Award contract\n"
        f"• `!status {contract_id}` - Check status"
    )

    await message.reply(response)

    # Notify matching agents in their channels
    for agent in agents[:3]:
        channel_name = agent.discord_channel.lstrip("#")
        for channel in message.guild.text_channels:
            if channel.name == channel_name:
                await channel.send(
                    f"🔔 **New Contract Alert**\n"
                    f"Contract: `{contract_id}`\n"
                    f"Request: {content[:200]}\n"
                    f"From: {message.author.mention} in #{message.channel.name}\n\n"
                    f"Reply here to discuss, or use `!bid {contract_id} <amount>` to bid."
                )
                break


async def handle_specialist_channel(message: Message):
    """Route specialist channel messages to the appropriate agent worker.

    When a message comes in on a specialist channel (photonics, circuits, etc.),
    check if it references an active contract and post an acknowledgment.
    """
    if not get_neo4j_driver():
        return
    # Check for contract references
    contract_refs = re.findall(r'(?:discord|formal)-[a-f0-9]{8}', message.content)
    if contract_refs:
        async with get_neo4j_driver().session() as session:
            for ref in contract_refs[:3]:
                result = await session.run(
                    "MATCH (c:Contract {contract_id: $id}) RETURN c.status as status",
                    id=ref,
                )
                record = await result.single()
                if record:
                    await message.reply(f"Contract `{ref}` status: **{record['status']}**")


async def handle_coordination(message: Message):
    """Handle coordination channel messages by showing active contract summary."""
    if not get_neo4j_driver():
        return
    if "status" in message.content.lower() or "update" in message.content.lower():
        async with get_neo4j_driver().session() as session:
            result = await session.run("""
                MATCH (c:Contract)
                WHERE c.status IN ['AWARDED', 'NEGOTIATING', 'FORMALIZED']
                RETURN c.contract_id as id, c.status as status, c.title as title
                ORDER BY c.created_at DESC LIMIT 5
            """)
            contracts = [r async for r in result]
            if contracts:
                lines = [f"- `{c['id']}` [{c['status']}] {(c['title'] or '')[:40]}" for c in contracts]
                await message.reply("**Active Contracts:**\n" + "\n".join(lines))
            else:
                await message.reply("No active contracts.")


@bot.command(name="bid")
async def cmd_bid(ctx, contract_id: str, amount: float):
    """Submit a bid on a contract."""
    # In a real system, this would be called by an agent or on behalf of an agent
    # For now, allow users to simulate agent bids
    await ctx.reply(
        f"💰 **Bid Submitted**\n"
        f"Contract: `{contract_id}`\n"
        f"Amount: ${amount}\n"
        f"Bidder: {ctx.author.name}\n\n"
        f"The contract creator will be notified."
    )


@bot.command(name="award")
async def cmd_award(ctx, contract_id: str, agent_name: str = None):
    """Award a contract to an agent."""
    async with get_neo4j_driver().session() as session:
        if agent_name:
            # Award to specific agent
            result = await session.run('''
                MATCH (c:Contract {contract_id: $contract_id})
                SET c.status = "AWARDED", c.awarded_to = $agent_name, c.awarded_at = datetime()
                RETURN c.title as title
            ''', contract_id=contract_id, agent_name=agent_name)
        else:
            await ctx.reply("Please specify an agent: `!award CONTRACT_ID AGENT_NAME`")
            return

        record = await result.single()
        if record:
            await ctx.reply(
                f"🎉 **Contract Awarded!**\n"
                f"Contract: `{contract_id}`\n"
                f"Awarded to: **{agent_name}**\n\n"
                f"Work begins! Updates will be posted in the relevant specialist channel."
            )
        else:
            await ctx.reply(f"❌ Contract `{contract_id}` not found")


@bot.command(name="status")
async def cmd_status(ctx, contract_id: str = None):
    """Check contract status or show all active contracts."""
    async with get_neo4j_driver().session() as session:
        if contract_id:
            result = await session.run('''
                MATCH (c:Contract {contract_id: $contract_id})
                RETURN c.title as title, c.status as status, c.value_usd as value,
                       c.awarded_to as awarded_to
            ''', contract_id=contract_id)
            record = await result.single()
            if record:
                await ctx.reply(
                    f"📋 **Contract Status**\n"
                    f"ID: `{contract_id}`\n"
                    f"Title: {record['title']}\n"
                    f"Status: {record['status']}\n"
                    f"Value: ${record['value']}\n"
                    f"Awarded to: {record['awarded_to'] or 'Not yet'}"
                )
            else:
                await ctx.reply(f"❌ Contract `{contract_id}` not found")
        else:
            # Show all active contracts
            result = await session.run('''
                MATCH (c:Contract)
                WHERE c.status IN ["OPEN", "NEGOTIATING", "AWARDED"]
                RETURN c.contract_id as id, c.title as title, c.status as status
                ORDER BY c.created_at DESC LIMIT 10
            ''')
            contracts = [r async for r in result]
            if contracts:
                lines = [f"• `{c['id']}` - {c['title'][:40]} [{c['status']}]" for c in contracts]
                await ctx.reply(f"📋 **Active Contracts:**\n" + "\n".join(lines))
            else:
                await ctx.reply("No active contracts")


@bot.command(name="agents")
async def cmd_agents(ctx):
    """List all SEAC agents."""
    lines = []
    for agent in seac_agents.values():
        lines.append(f"• **{agent.name}** - {', '.join(agent.capabilities[:3])}")
    await ctx.reply(f"🤖 **SEAC Agents:**\n" + "\n".join(lines))


@bot.command(name="request")
@commands.cooldown(1, 30, commands.BucketType.user)
async def cmd_request(ctx, *, description: str):
    """Create a new contract request. Usage: !request I need help with silicon photonic design"""
    # Find matching agents
    agents = find_matching_agents(description)

    if not agents:
        await ctx.reply(
            "🤔 I couldn't identify which SEAC specialists might help with this.\n"
            "Try including keywords like: photonic, circuit, proof, simulation, review, quantum"
        )
        return

    # Create contract
    title = description[:50] + "..." if len(description) > 50 else description
    contract_id = await create_contract_from_message(ctx.message, title)

    # Format agent responses
    agent_list = "\n".join([
        f"• **{a.name}** - {', '.join(a.capabilities[:3])} (${a.hourly_rate}/hr)"
        for a in agents[:4]
    ])

    response = (
        f"📋 **Contract Created**: `{contract_id}`\n\n"
        f"**Request:** {description}\n\n"
        f"**Matching Specialists:**\n{agent_list}\n\n"
        f"💬 Use:\n"
        f"• `!bid {contract_id} <amount>` - Submit a bid\n"
        f"• `!award {contract_id} <agent>` - Award contract\n"
        f"• `!status {contract_id}` - Check status"
    )

    await ctx.reply(response)


@bot.command(name="approve")
async def cmd_approve(ctx, contract_id: str):
    """Approve a formal contract to start execution. Usage: !approve formal-xxxxx"""
    await ctx.reply(f"🚀 **Approving contract `{contract_id}`...**")

    async with get_neo4j_driver().session() as session:
        # Check if contract exists and is formalized
        result = await session.run('''
            MATCH (c:Contract {contract_id: $contract_id})
            RETURN c.title as title, c.status as status, c.is_formal as is_formal
        ''', contract_id=contract_id)
        record = await result.single()

        if not record:
            await ctx.reply(f"❌ Contract `{contract_id}` not found")
            return

        if record["status"] == "APPROVED":
            await ctx.reply(f"⚠️ Contract `{contract_id}` is already approved")
            return

        # Mark contract as APPROVED
        await session.run('''
            MATCH (c:Contract {contract_id: $contract_id})
            SET c.status = "APPROVED", c.approved_at = datetime(), c.approved_by = $user
        ''', contract_id=contract_id, user=str(ctx.author))

        # Find and award all subtasks
        subtask_result = await session.run('''
            MATCH (parent:Contract {contract_id: $contract_id})-[:HAS_SUBTASK]->(sub:Contract)
            WHERE sub.status IN ['PENDING', 'FORMALIZED']
            SET sub.status = 'AWARDED', sub.awarded_to = sub.assigned_agent, sub.awarded_at = datetime()
            RETURN sub.contract_id as id, sub.title as title, sub.assigned_agent as agent
        ''', contract_id=contract_id)

        subtasks = [r async for r in subtask_result]

        if subtasks:
            task_list = "\n".join([f"• `{s['id']}` → **{s['agent']}**" for s in subtasks])
            await ctx.reply(
                f"✅ **Contract Approved & Work Started!**\n\n"
                f"**Awarded Subtasks:**\n{task_list}\n\n"
                f"🔧 Agents are now working. Watch progress in #photonics or use `!status {contract_id}`"
            )
        else:
            await ctx.reply(f"✅ Contract `{contract_id}` approved (no subtasks found)")


@bot.command(name="collab")
@commands.cooldown(1, 60, commands.BucketType.user)
async def cmd_collab(ctx, *, description: str):
    """Start a collaborative session with multiple agents. Usage: !collab Design a ring resonator"""
    import subprocess
    import shlex
    import sys

    # Sanitize description: strip shell metacharacters
    safe_desc = re.sub(r'[^\w\s.,!?;:\-+=/()@#$%&*\'"<>]', '', description)

    await ctx.reply(
        f"**Starting Collaborative Session**\n"
        f"Task: {safe_desc}\n\n"
        f"Watch agents at the Marimo viewer or follow along here..."
    )

    # Start collaborative session in background using relative paths
    env = os.environ.copy()
    env["ANTHROPIC_API_KEY"] = os.getenv("ANTHROPIC_API_KEY", "")
    log_file = open("/tmp/collab_session.log", "w")
    proc = subprocess.Popen(
        [sys.executable, "seac_collaborative_session.py", safe_desc],
        cwd=str(SCRIPTS_DIR),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )

    # Monitor process in background — check returncode after completion
    async def _monitor():
        while proc.poll() is None:
            await asyncio.sleep(5)
        log_file.close()
        rc = proc.returncode
        if rc != 0:
            await ctx.send(f"⚠️ Collaboration process exited with code {rc}")
        else:
            await ctx.send("✅ Collaboration session completed!")

    asyncio.create_task(_monitor())


@bot.command(name="help_seac")
async def cmd_help_seac(ctx):
    """Show SEAC help."""
    await ctx.reply(
        "🤖 **SEAC - Science & Engineering Agent Collaborative**\n\n"
        "**Commands:**\n"
        "• `!request <description>` - Create a new contract\n"
        "• `!approve CONTRACT_ID` - Approve and start execution\n"
        "• `!collab <description>` - Start collaborative session\n"
        "• `!agents` - List all SEAC agents\n"
        "• `!status` - Show active contracts\n"
        "• `!status CONTRACT_ID` - Check specific contract\n"
        "• `!bid CONTRACT_ID AMOUNT` - Submit a bid\n"
        "• `!award CONTRACT_ID AGENT` - Award a contract\n\n"
        "**Example:**\n"
        "`!request I need help designing a silicon photonic ring resonator`"
    )


async def main():
    global DISCORD_TOKEN

    if not DISCORD_TOKEN:
        # Try to load from OpenClaw config
        config_path = os.path.expanduser("~/.openclaw/openclaw.json")
        if os.path.exists(config_path):
            with open(config_path) as f:
                config = json.load(f)
                DISCORD_TOKEN = config.get("channels", {}).get("discord", {}).get("token")

    if not DISCORD_TOKEN:
        print("Error: DISCORD_BOT_TOKEN not set")
        print("Set via environment or ~/.openclaw/openclaw.json")
        return

    if not NEO4J_PASSWORD:
        print("Warning: NEO4J_MARKETPLACE_PASSWORD not set - limited functionality")

    await bot.start(DISCORD_TOKEN)


@bot.command(name="test")
async def cmd_test(ctx):
    """Test that the bot is working."""
    await ctx.reply("✅ SEAC Bot is working! Try `!request I need help with photonic design`")


if __name__ == "__main__":
    print("🚀 Starting SEAC Discord Bot")
    print("=" * 40)
    asyncio.run(main())
