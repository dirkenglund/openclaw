"""
SEAC shared API helpers - Claude API, Discord messaging, Neo4j driver.

Single implementations used by all SEAC modules. No duplication.
"""
import json
import httpx
from pathlib import Path
from typing import Optional

from neo4j import AsyncGraphDatabase

from seac_config import (
    NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD,
    ANTHROPIC_API_KEY, ANTHROPIC_MODEL, API_TIMEOUT,
    DISCORD_BOT_TOKEN,
)

__all__ = (
    "call_claude", "send_discord", "get_neo4j_driver",
    "parse_json_response",
)

# --- Shared HTTP client ---
_http_client: Optional[httpx.AsyncClient] = None


async def get_http_client() -> httpx.AsyncClient:
    """Get or create a shared HTTP client."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=API_TIMEOUT)
    return _http_client


# --- Shared Neo4j driver ---
_neo4j_driver = None


def get_neo4j_driver():
    """Get or create a shared Neo4j driver."""
    global _neo4j_driver
    if _neo4j_driver is None and NEO4J_URI and NEO4J_PASSWORD:
        _neo4j_driver = AsyncGraphDatabase.driver(
            NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD)
        )
    return _neo4j_driver


# --- Claude API ---
async def call_claude(
    prompt: str,
    system: str = "",
    model: str = ANTHROPIC_MODEL,
    max_tokens: int = 4096,
) -> str:
    """Call Claude API. Returns response text or raises on failure."""
    if not ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY not set")

    client = await get_http_client()
    resp = await client.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
    )

    if resp.status_code != 200:
        raise RuntimeError(f"Claude API error {resp.status_code}: {resp.text[:200]}")

    return resp.json()["content"][0]["text"]


def parse_json_response(text: str) -> dict:
    """Parse JSON from a Claude response, handling markdown code blocks.

    Raises ValueError if parsing fails (never silently swallows errors).
    """
    cleaned = text.strip()

    # Strip markdown code block wrappers
    if "```json" in cleaned:
        cleaned = cleaned.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in cleaned:
        cleaned = cleaned.split("```", 1)[1].split("```", 1)[0]

    cleaned = cleaned.strip()

    # Handle multiple JSON objects (take the first valid one)
    if cleaned.startswith("{"):
        depth = 0
        end = 0
        for i, ch in enumerate(cleaned):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if end > 0:
            cleaned = cleaned[:end]

    return json.loads(cleaned)


# --- Discord messaging ---
async def send_discord(
    channel_name: str,
    message: str,
    file_path: Optional[Path] = None,
) -> None:
    """Send a message to a Discord channel, optionally with a file."""
    if not DISCORD_BOT_TOKEN:
        return

    channel_name = channel_name.lstrip("#")
    client = await get_http_client()
    headers = {"Authorization": f"Bot {DISCORD_BOT_TOKEN}"}

    try:
        guilds = (
            await client.get(
                "https://discord.com/api/v10/users/@me/guilds",
                headers=headers,
            )
        ).json()

        if not isinstance(guilds, list):
            return

        guild_id = next(
            (g["id"] for g in guilds if "openclaw" in g.get("name", "").lower()),
            None,
        )
        if not guild_id:
            return

        channels = (
            await client.get(
                f"https://discord.com/api/v10/guilds/{guild_id}/channels",
                headers=headers,
            )
        ).json()

        if not isinstance(channels, list):
            return

        channel_id = next(
            (
                c["id"]
                for c in channels
                if c.get("name") == channel_name and c.get("type") == 0
            ),
            None,
        )
        if not channel_id:
            return

        if file_path and file_path.exists():
            with open(file_path, "rb") as f:
                await client.post(
                    f"https://discord.com/api/v10/channels/{channel_id}/messages",
                    headers=headers,
                    data={"content": message},
                    files={"file": (file_path.name, f)},
                    timeout=30.0,
                )
        else:
            await client.post(
                f"https://discord.com/api/v10/channels/{channel_id}/messages",
                headers=headers,
                json={"content": message},
                timeout=10.0,
            )
    except Exception as e:
        print(f"[Discord] Send failed: {e}")
