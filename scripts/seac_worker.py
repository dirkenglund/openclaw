#!/usr/bin/env python3
"""
SEAC Agent Worker - Polls marketplace for contracts and coordinates via Discord.

Each SEAC agent runs as a worker that:
1. Polls the marketplace for relevant contracts
2. Auto-bids on matching contracts based on capabilities
3. Executes awarded work using specialized tools
4. Reports progress and results via Discord
"""

import asyncio
import os
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

try:
    import discord
    DISCORD_AVAILABLE = True
except ImportError:
    DISCORD_AVAILABLE = False

from seac_config import NEO4J_PASSWORD
from seac_api import get_neo4j_driver, call_claude, send_discord, get_http_client
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
OPENCLAW_GATEWAY = os.getenv("OPENCLAW_GATEWAY", "http://127.0.0.1:18800")
OPENCLAW_TOKEN = os.getenv("OPENCLAW_GATEWAY_TOKEN")

# Discord client (shared across workers)
discord_client: Optional["discord.Client"] = None
discord_ready = asyncio.Event()

# Agent configuration
POLL_INTERVAL = int(os.getenv("SEAC_POLL_INTERVAL", "60"))  # seconds


@dataclass
class Contract:
    """Marketplace contract."""
    contract_id: str
    title: str
    description: str
    value_usd: float
    deadline: str
    required_capabilities: list[str]
    status: str
    discord_channel: Optional[str] = None


@dataclass
class SEACWorker:
    """SEAC agent worker."""
    agent_id: str
    name: str
    capabilities: list[str]
    tools: list[str]
    discord_channel: str
    hourly_rate_tfc: float = 50.0

    async def get_matching_contracts(self, session) -> list[Contract]:
        """Find contracts matching this agent's capabilities."""
        # Also check for NEGOTIATING status (Discord contracts)
        query = """
        MATCH (c:Contract)
        WHERE c.status IN ['OPEN', 'NEGOTIATING']
        AND any(cap IN c.required_capabilities WHERE cap IN $capabilities)
        AND NOT EXISTS {
            MATCH (a:Agent {agent_id: $agent_id})-[:BID]->(c)
        }
        RETURN c.contract_id as contract_id,
               c.title as title,
               c.description as description,
               c.value_usd as value_usd,
               c.deadline as deadline,
               c.required_capabilities as required_capabilities,
               c.status as status,
               c.discord_channel as discord_channel
        ORDER BY c.created_at DESC
        LIMIT 10
        """
        result = await session.run(
            query,
            agent_id=self.agent_id,
            capabilities=self.capabilities
        )
        contracts = []
        async for record in result:
            contracts.append(Contract(
                contract_id=record["contract_id"],
                title=record["title"],
                description=record["description"],
                value_usd=record["value_usd"],
                deadline=record["deadline"],
                required_capabilities=record["required_capabilities"] or [],
                status=record["status"],
                discord_channel=record.get("discord_channel")
            ))
        return contracts

    async def submit_bid(self, session, contract: Contract) -> bool:
        """Submit a bid for a contract."""
        # Calculate bid amount based on value and hourly rate
        bid_amount = min(contract.value_usd * 0.8, self.hourly_rate_tfc * 4)  # Cap at 4 hours

        query = """
        MATCH (a:Agent {agent_id: $agent_id})
        MATCH (c:Contract {contract_id: $contract_id})
        MERGE (a)-[b:BID]->(c)
        SET b.bid_amount_tfc = $bid_amount,
            b.status = 'PENDING',
            b.submitted_at = datetime(),
            b.proposal = $proposal
        RETURN b.bid_amount_tfc as amount
        """
        proposal = f"I can complete this using my expertise in {', '.join(self.capabilities[:3])}. " \
                   f"Tools available: {', '.join(self.tools[:3])}."

        result = await session.run(
            query,
            agent_id=self.agent_id,
            contract_id=contract.contract_id,
            bid_amount=bid_amount,
            proposal=proposal
        )
        record = await result.single()
        return record is not None

    async def check_awarded_contracts(self, session) -> list[Contract]:
        """Check for contracts awarded to this agent."""
        query = """
        MATCH (a:Agent {agent_id: $agent_id})-[:AWARDED]->(c:Contract {status: 'IN_PROGRESS'})
        RETURN c.contract_id as contract_id,
               c.title as title,
               c.description as description,
               c.value_usd as value_usd,
               c.deadline as deadline,
               c.required_capabilities as required_capabilities,
               c.status as status
        """
        result = await session.run(query, agent_id=self.agent_id)
        contracts = []
        async for record in result:
            contracts.append(Contract(
                contract_id=record["contract_id"],
                title=record["title"],
                description=record["description"],
                value_usd=record["value_usd"],
                deadline=record["deadline"],
                required_capabilities=record["required_capabilities"] or [],
                status=record["status"]
            ))
        return contracts

    async def send_discord_message(self, channel: str, message: str, guild_name: str = "openclaw-dirk-discord-serv"):
        """Send message to Discord directly via discord.py or API."""
        if not DISCORD_BOT_TOKEN:
            print(f"[Discord] No token - would send to {channel}: {message[:80]}...")
            return

        channel_name = channel.lstrip("#")

        try:
            # Use Discord HTTP API directly
            async with httpx.AsyncClient() as client:
                # First get guilds
                headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}
                guilds_resp = await client.get(
                    "https://discord.com/api/v10/users/@me/guilds",
                    headers=headers,
                    timeout=10.0
                )
                if guilds_resp.status_code != 200:
                    print(f"[Discord] Failed to get guilds: {guilds_resp.status_code}")
                    return

                guilds = guilds_resp.json()
                guild_id = None
                for g in guilds:
                    if g["name"] == guild_name:
                        guild_id = g["id"]
                        break

                if not guild_id:
                    print(f"[Discord] Guild {guild_name} not found")
                    return

                # Get channels
                channels_resp = await client.get(
                    f"https://discord.com/api/v10/guilds/{guild_id}/channels",
                    headers=headers,
                    timeout=10.0
                )
                if channels_resp.status_code != 200:
                    print(f"[Discord] Failed to get channels: {channels_resp.status_code}")
                    return

                channels = channels_resp.json()
                channel_id = None
                for ch in channels:
                    if ch.get("name") == channel_name and ch.get("type") == 0:  # Text channel
                        channel_id = ch["id"]
                        break

                if not channel_id:
                    print(f"[Discord] Channel {channel_name} not found")
                    return

                # Send message
                send_resp = await client.post(
                    f"https://discord.com/api/v10/channels/{channel_id}/messages",
                    headers=headers,
                    json={"content": message},
                    timeout=10.0
                )
                if send_resp.status_code in [200, 201]:
                    print(f"[Discord] ✅ Sent to #{channel_name}")
                else:
                    print(f"[Discord] Failed to send: {send_resp.status_code} - {send_resp.text}")

        except Exception as e:
            print(f"[Discord] Error: {e}")

    async def run_work_cycle(self, driver):
        """Run one work cycle: poll, bid, execute."""
        async with driver.session() as session:
            # 1. Check for matching open contracts
            contracts = await self.get_matching_contracts(session)
            if contracts:
                print(f"[{self.name}] Found {len(contracts)} matching contracts")
                for contract in contracts[:3]:  # Bid on top 3
                    success = await self.submit_bid(session, contract)
                    if success:
                        print(f"  Bid submitted: {contract.title} (${contract.value_usd})")

                        # Calculate bid amount (same as in submit_bid)
                        bid_amount = min(contract.value_usd * 0.8, self.hourly_rate_tfc * 4)

                        # Post to the contract's Discord channel if it's a Discord contract
                        if contract.discord_channel:
                            # Extract channel name from "TextChannel(name='general')" format
                            channel_name = contract.discord_channel
                            if "name='" in channel_name:
                                channel_name = channel_name.split("name='")[1].split("'")[0]
                            channel_name = channel_name.lstrip("#")

                            await self.send_discord_message(
                                f"#{channel_name}",
                                f"💰 **{self.name}** bid on contract `{contract.contract_id}`\n"
                                f"**Bid:** ${bid_amount:.0f}\n"
                                f"**Capabilities:** {', '.join(self.capabilities[:3])}\n\n"
                                f"Award with: `!award {contract.contract_id} \"{self.name}\"`"
                            )
                        else:
                            await self.send_discord_message(
                                "#contracts",
                                f"🤖 **{self.name}** bid on: {contract.title}\n"
                                f"Value: ${contract.value_usd} | Deadline: {contract.deadline}"
                            )

            # 2. Check for awarded work
            awarded = await self.check_awarded_contracts(session)
            if awarded:
                print(f"[{self.name}] {len(awarded)} contracts in progress")
                for contract in awarded:
                    await self.send_discord_message(
                        self.discord_channel,
                        f"📋 Working on: **{contract.title}**\n"
                        f"Status: IN_PROGRESS | Deadline: {contract.deadline}"
                    )


async def load_agent_config(driver, agent_id: str) -> Optional[SEACWorker]:
    """Load agent configuration from Neo4j."""
    async with driver.session() as session:
        query = """
        MATCH (a:Agent {agent_id: $agent_id, collective: 'SEAC'})
        RETURN a.agent_id as agent_id,
               a.name as name,
               a.capabilities as capabilities,
               a.tools as tools,
               a.discord_channel as discord_channel,
               a.hourly_rate_tfc as hourly_rate_tfc
        """
        result = await session.run(query, agent_id=agent_id)
        record = await result.single()
        if record:
            return SEACWorker(
                agent_id=record["agent_id"],
                name=record["name"],
                capabilities=record["capabilities"] or [],
                tools=record["tools"] or [],
                discord_channel=record["discord_channel"] or "#general",
                hourly_rate_tfc=record["hourly_rate_tfc"] or 50.0
            )
        return None


async def main(agent_id: str):
    """Run the SEAC agent worker."""
    if not NEO4J_PASSWORD:
        print("Error: NEO4J_MARKETPLACE_PASSWORD not set")
        return

    driver = get_neo4j_driver()

    try:
        # Load agent config
        worker = await load_agent_config(driver, agent_id)
        if not worker:
            print(f"Error: Agent {agent_id} not found in SEAC collective")
            return

        print(f"\n🤖 SEAC Worker Started: {worker.name}")
        print(f"   Agent ID: {worker.agent_id}")
        print(f"   Capabilities: {', '.join(worker.capabilities[:3])}...")
        print(f"   Discord: {worker.discord_channel}")
        print(f"   Poll interval: {POLL_INTERVAL}s")
        print()

        # Announce startup
        await worker.send_discord_message(
            worker.discord_channel,
            f"🟢 **{worker.name}** online and ready for contracts!\n"
            f"Capabilities: {', '.join(worker.capabilities[:3])}"
        )

        # Main work loop
        while True:
            try:
                await worker.run_work_cycle(driver)
            except Exception as e:
                print(f"[{worker.name}] Work cycle error: {e}")

            await asyncio.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print(f"\n[{agent_id}] Shutting down...")
    finally:
        await driver.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="SEAC Agent Worker")
    parser.add_argument("--agent", "-a", required=True, help="Agent ID (e.g., seac-photonics)")
    parser.add_argument("--poll-interval", "-p", type=int, default=60, help="Poll interval in seconds")
    args = parser.parse_args()

    if args.poll_interval:
        os.environ["SEAC_POLL_INTERVAL"] = str(args.poll_interval)

    asyncio.run(main(args.agent))
