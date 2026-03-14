#!/usr/bin/env python3
"""SEAC Interactive CLI - Manage the Science & Engineering Agent Collective."""

import asyncio
import sys
import uuid
from datetime import datetime, timedelta

from seac_config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD
from seac_api import get_neo4j_driver


class SEACCLI:
    def __init__(self):
        self.driver = None

    async def connect(self):
        if not NEO4J_PASSWORD:
            print("Error: NEO4J_MARKETPLACE_PASSWORD not set")
            sys.exit(1)
        self.driver = get_neo4j_driver()

    async def close(self):
        if self.driver:
            await self.driver.close()

    async def status(self):
        """Show full SEAC status."""
        async with self.driver.session() as session:
            print("\n" + "=" * 60)
            print("           🤖 SEAC COLLECTIVE STATUS")
            print("=" * 60)

            # Agents
            result = await session.run(
                'MATCH (a:Agent {collective: "SEAC"}) RETURN a.name as name, a.role as role ORDER BY a.role, a.name'
            )
            print("\n📋 REGISTERED AGENTS:")
            async for r in result:
                icon = "🎯" if r["role"] == "coordinator" else "🔬" if r["role"] == "specialist" else "✅"
                print(f'   {icon} {r["name"]:25} [{r["role"]}]')

            # Open contracts
            result = await session.run('''
                MATCH (c:Contract {status: "OPEN"})
                WHERE c.contract_id STARTS WITH "test-" OR c.created_by = "seac-cli"
                RETURN c.contract_id as id, c.title as title, c.value_usd as value,
                       c.required_capabilities as caps
                ORDER BY c.value_usd DESC
            ''')
            print("\n📄 OPEN CONTRACTS:")
            contracts = [r async for r in result]
            if contracts:
                for r in contracts:
                    caps = ", ".join(r["caps"][:2]) if r["caps"] else "any"
                    print(f'   ${r["value"]:>6.0f} | {r["title"][:40]:40} | {caps}')
            else:
                print("   (none)")

            # In-progress
            result = await session.run('''
                MATCH (a:Agent)-[:AWARDED]->(c:Contract {status: "IN_PROGRESS"})
                RETURN a.name as agent, c.title as title
            ''')
            print("\n🔧 IN PROGRESS:")
            in_progress = [r async for r in result]
            if in_progress:
                for r in in_progress:
                    print(f'   {r["title"][:40]:40} → {r["agent"]}')
            else:
                print("   (none)")

            # Pending bids
            result = await session.run('''
                MATCH (a:Agent {collective: "SEAC"})-[b:BID {status: "PENDING"}]->(c:Contract)
                RETURN a.name as agent, c.title as contract, c.contract_id as contract_id,
                       b.bid_amount_tfc as amount
                ORDER BY c.title, b.bid_amount_tfc
            ''')
            print("\n💰 PENDING BIDS:")
            bids = [r async for r in result]
            if bids:
                for r in bids:
                    print(f'   ${r["amount"]:>6.0f} | {r["agent"]:20} → {r["contract"][:35]}')
            else:
                print("   (none)")

            print("\n" + "=" * 60)

    async def post_contract(self, title: str, capabilities: list, value: float = 100.0):
        """Post a new contract to the marketplace."""
        contract_id = f"seac-{uuid.uuid4().hex[:8]}"
        deadline = (datetime.utcnow() + timedelta(days=7)).isoformat() + "Z"

        async with self.driver.session() as session:
            await session.run('''
                CREATE (c:Contract {
                    contract_id: $contract_id,
                    title: $title,
                    description: $description,
                    value_usd: $value,
                    deadline: $deadline,
                    required_capabilities: $capabilities,
                    status: "OPEN",
                    created_at: datetime(),
                    created_by: "seac-cli"
                })
            ''',
                contract_id=contract_id,
                title=title,
                description=f"Contract: {title}. Requires: {', '.join(capabilities)}",
                value=value,
                deadline=deadline,
                capabilities=capabilities
            )

        print(f"\n✅ Contract Posted!")
        print(f"   ID: {contract_id}")
        print(f"   Title: {title}")
        print(f"   Value: ${value}")
        print(f"   Capabilities: {', '.join(capabilities)}")
        print(f"\n⏳ Agents will bid within 60 seconds...")
        return contract_id

    async def award(self, contract_id: str = None, agent_name: str = None):
        """Award a contract to the highest bidder or specified agent."""
        async with self.driver.session() as session:
            if contract_id and agent_name:
                # Award to specific agent
                result = await session.run('''
                    MATCH (a:Agent)-[b:BID]->(c:Contract {contract_id: $contract_id})
                    WHERE a.name = $agent_name
                    SET c.status = "IN_PROGRESS", b.status = "AWARDED"
                    CREATE (a)-[:AWARDED {awarded_at: datetime()}]->(c)
                    RETURN a.name as agent, c.title as title, b.bid_amount_tfc as amount
                ''', contract_id=contract_id, agent_name=agent_name)
            else:
                # Find first pending bid and award
                result = await session.run('''
                    MATCH (a:Agent {collective: "SEAC"})-[b:BID {status: "PENDING"}]->(c:Contract {status: "OPEN"})
                    WITH a, b, c ORDER BY b.bid_amount_tfc DESC LIMIT 1
                    SET c.status = "IN_PROGRESS", b.status = "AWARDED"
                    CREATE (a)-[:AWARDED {awarded_at: datetime()}]->(c)
                    RETURN a.name as agent, c.title as title, b.bid_amount_tfc as amount, c.contract_id as id
                ''')

            record = await result.single()
            if record:
                print(f"\n🎉 CONTRACT AWARDED!")
                print(f"   Title: {record['title']}")
                print(f"   Winner: {record['agent']}")
                print(f"   Bid: ${record['amount']}")
            else:
                print("\n❌ No pending bids to award")

    async def complete(self, contract_id: str):
        """Mark a contract as completed."""
        async with self.driver.session() as session:
            result = await session.run('''
                MATCH (a:Agent)-[:AWARDED]->(c:Contract {contract_id: $contract_id})
                SET c.status = "COMPLETED", c.completed_at = datetime()
                RETURN a.name as agent, c.title as title
            ''', contract_id=contract_id)
            record = await result.single()
            if record:
                print(f"\n✅ CONTRACT COMPLETED!")
                print(f"   {record['title']}")
                print(f"   Completed by: {record['agent']}")
            else:
                print(f"\n❌ Contract {contract_id} not found or not in progress")

    async def agents(self):
        """List all SEAC agents with their capabilities."""
        async with self.driver.session() as session:
            result = await session.run('''
                MATCH (a:Agent {collective: "SEAC"})
                RETURN a.name as name, a.role as role, a.capabilities as caps,
                       a.tools as tools, a.hourly_rate_tfc as rate
                ORDER BY a.role, a.name
            ''')
            print("\n🤖 SEAC AGENTS:")
            print("-" * 80)
            async for r in result:
                print(f"\n{r['name']} ({r['role']})")
                print(f"  Rate: ${r['rate']}/hr")
                print(f"  Capabilities: {', '.join(r['caps'][:4])}")
                print(f"  Tools: {', '.join(r['tools'][:3])}")


async def main():
    cli = SEACCLI()
    await cli.connect()

    if len(sys.argv) < 2:
        print("""
SEAC CLI - Science & Engineering Agent Collective

Usage:
  seac_cli.py status                         Show full status
  seac_cli.py agents                         List all agents
  seac_cli.py post "Title" cap1,cap2 100     Post contract
  seac_cli.py award                          Award top bid
  seac_cli.py award CONTRACT_ID AGENT_NAME   Award to specific agent
  seac_cli.py complete CONTRACT_ID           Mark complete
        """)
        await cli.status()
    elif sys.argv[1] == "status":
        await cli.status()
    elif sys.argv[1] == "agents":
        await cli.agents()
    elif sys.argv[1] == "post":
        title = sys.argv[2] if len(sys.argv) > 2 else "Test Contract"
        caps = sys.argv[3].split(",") if len(sys.argv) > 3 else ["general"]
        value = float(sys.argv[4]) if len(sys.argv) > 4 else 100.0
        await cli.post_contract(title, caps, value)
    elif sys.argv[1] == "award":
        if len(sys.argv) > 3:
            await cli.award(sys.argv[2], sys.argv[3])
        else:
            await cli.award()
    elif sys.argv[1] == "complete":
        await cli.complete(sys.argv[2])
    else:
        print(f"Unknown command: {sys.argv[1]}")

    await cli.close()


if __name__ == "__main__":
    asyncio.run(main())
