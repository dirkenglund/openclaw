#!/usr/bin/env python3
"""Create a test contract to verify SEAC agent bidding."""

import asyncio
import os
from datetime import datetime, timedelta
from neo4j import AsyncGraphDatabase
import uuid

NEO4J_URI = os.getenv("NEO4J_MARKETPLACE_URI", "neo4j+s://675decc8.databases.neo4j.io")
NEO4J_USER = os.getenv("NEO4J_MARKETPLACE_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_MARKETPLACE_PASSWORD")


async def create_test_contract(session, title: str, capabilities: list[str], value_usd: float = 100.0):
    """Create a test contract."""
    contract_id = f"test-{uuid.uuid4().hex[:8]}"
    deadline = (datetime.utcnow() + timedelta(days=7)).isoformat() + "Z"

    query = """
    CREATE (c:Contract {
        contract_id: $contract_id,
        title: $title,
        description: $description,
        value_usd: $value_usd,
        deadline: $deadline,
        required_capabilities: $capabilities,
        status: 'OPEN',
        created_at: datetime(),
        created_by: 'test-client'
    })
    RETURN c.contract_id as contract_id
    """

    result = await session.run(
        query,
        contract_id=contract_id,
        title=title,
        description=f"Test contract for verifying SEAC agent bidding. Required capabilities: {', '.join(capabilities)}",
        value_usd=value_usd,
        deadline=deadline,
        capabilities=capabilities
    )
    record = await result.single()
    return record["contract_id"] if record else None


async def main():
    """Create test contracts for each SEAC specialty."""
    if not NEO4J_PASSWORD:
        print("Error: NEO4J_MARKETPLACE_PASSWORD not set")
        return

    driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))

    test_contracts = [
        ("Waveguide Mode Analysis", ["silicon-photonics", "mode-analysis"], 150.0),
        ("Cavity QED Simulation Review", ["quantum-optics", "cavity-qed"], 200.0),
        ("Lean 4 Theorem Formalization", ["lean4-proofs", "formal-verification"], 175.0),
        ("Circuit Design Review", ["circuit-design", "spice-simulation"], 125.0),
        ("API Security Audit", ["code-review", "security-audit"], 100.0),
    ]

    try:
        async with driver.session() as session:
            print("Creating test contracts...")
            print("=" * 50)

            for title, caps, value in test_contracts:
                contract_id = await create_test_contract(session, title, caps, value)
                if contract_id:
                    print(f"✅ Created: {title}")
                    print(f"   ID: {contract_id}")
                    print(f"   Capabilities: {', '.join(caps)}")
                    print(f"   Value: ${value}")
                    print()

            print("Test contracts created successfully!")
            print("Run SEAC workers to see them bid on these contracts.")

    finally:
        await driver.close()


if __name__ == "__main__":
    asyncio.run(main())
