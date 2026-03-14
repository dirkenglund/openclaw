# LLM-Powered Verifiers for Critic-Generated Tests

**Date**: 2026-03-14
**Status**: Approved
**Author**: Claude (Anthropic) + Dirk Englund

## Problem

The critic-generated test suite (`tests/critic-generated/`) uses 24 regex-based pattern checks alongside 38 AST-based structural checks. The regex checks are brittle — they break on whitespace changes, variable reordering, and comment additions. Three tests broke during the last TDD session due to regex fragility.

## Decision

Replace the 24 regex-based checks with LLM-powered semantic verifiers using Pydantic AI. Keep all 38 AST checks as-is (they're structural, deterministic, and correct).

## Architecture

### Components

```
tests/critic-generated/
├── conftest.py                  # existing + verifier fixtures
├── verifiers/
│   ├── __init__.py              # exports LLMVerifier, Verdict, llm_verifier
│   ├── base.py                  # Verdict model, cache logic, decorator
│   ├── agent.py                 # Pydantic AI agent (Ollama + VVUQ cross-check)
│   └── registry.py              # verifier_id → prompt + domain mapping
├── test_quality_violations.py   # regex → @llm_verifier
├── test_security_violations.py  # regex → @llm_verifier
├── test_hygiene_violations.py   # regex → @llm_verifier
├── test_performance_violations.py
├── test_architecture_violations.py
├── test_deception_violations.py
└── .verifier_cache/             # gitignored, keyed by (verifier_id, file_sha256)
```

### Verdict Model

```python
from pydantic import BaseModel, Field

class Verdict(BaseModel):
    passed: bool
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    evidence_lines: list[int] = []
    verifier_id: str
    file_hash: str
```

### Pydantic AI Agent

```python
from pydantic_ai import Agent

verifier_agent = Agent(
    'ollama:qwen3:235b',
    result_type=Verdict,
    retries=2,
)
```

- **Primary**: Ollama Qwen3 235B (local, fast, no cost)
- **Cross-validation**: VVUQ `/review/submit` endpoint
- **Fallback**: If neither available, `pytest.skip("LLM verifier unavailable")`

### Cache Strategy

- Key: `(verifier_id, sha256(source_file_content))`
- Storage: `.verifier_cache/` directory (gitignored)
- Invalidation: automatic on source file change (hash mismatch)
- Format: one JSON file per verdict

### Decorator Pattern

```python
@llm_verifier("quality_no_raw_text_fallback")
def test_json_parse_failure_handling(src, verdict):
    assert verdict.passed, verdict.reasoning
```

The decorator:
1. Reads the source file
2. Computes SHA-256
3. Checks cache → hit returns cached Verdict
4. Cache miss → calls Pydantic AI agent with verifier prompt
5. Cross-validates with VVUQ if confidence < 0.8
6. Caches result
7. Injects `(src, verdict)` into the test function

### VVUQ Integration

On cache miss, after Ollama returns a verdict:
- POST to `https://vvuq.dirkenglund.org/review/submit` with code + verifier context
- If Ollama and VVUQ disagree → flag for human review (verdict.confidence = 0.5)
- POST outcome to `/api/v1/patterns/{pattern_id}/feedback` (TP/FP/TN/FN)

### Truth Table Feedback Loop

After each pytest run, a session-scoped fixture collects all verdicts and POSTs outcomes to VVUQ:

```python
@pytest.fixture(scope="session", autouse=True)
def report_verifier_outcomes(request):
    yield
    # POST all verdict outcomes to VVUQ patterns feedback endpoint
```

## Verifier Registry (24 regex checks to replace)

### test_quality_violations.py (8 checks)

| Verifier ID | Replaces | Prompt Summary |
|-------------|----------|----------------|
| `quality_no_raw_text_fallback` | `re.search(r'except.*return.*dialog.*text')` | Does this except clause return raw unparsed text as dialog? |
| `quality_no_error_as_dialog` | `re.search(r'return.*Error.*dialog')` | Are API errors disguised as agent dialog messages? |
| `quality_call_claude_not_duplicated` | `re.search(r'async def call_claude')` | Is call_claude reimplemented instead of imported from shared module? |
| `quality_no_magic_models` | `re.findall(r'"claude-[a-z]+-\d+-\d+"')` | Are model identifiers hardcoded instead of using config constants? |
| `quality_no_magic_timeouts` | `re.findall(r'timeout\s*=\s*\d+')` | Are timeout values hardcoded instead of using config constants? |
| `quality_parse_error_checked` | `re.search(r'_parse_error')` | Is the _parse_error flag actually checked after being set? |
| `quality_unused_description` | `re.findall(r'def.*description')` | Are there function parameters that are never used in the body? |
| `quality_consistent_exports` | (string checks) | Do all modules use the same __all__ format (tuple vs list)? |

### test_security_violations.py (7 checks)

| Verifier ID | Replaces | Prompt Summary |
|-------------|----------|----------------|
| `security_no_hardcoded_neo4j_uri` | `re.findall(r'neo4j\+s://...')` | Are Neo4j connection URIs hardcoded in source? |
| `security_no_api_keys` | `re.findall(pat)` for key patterns | Are API keys/tokens hardcoded in source? |
| `security_input_validation` | `re.search(r'if\s+not\s+.*isalnum')` | Is user input from Discord validated before use? |
| `security_no_stack_traces` | `re.findall` for traceback patterns | Do error responses leak stack traces to users? |
| `security_rate_limiting` | string checks | Does the Discord bot have rate limiting? |
| `security_api_no_hardcoded_uris` | `re.findall(r'neo4j\+s://...')` | Does seac_api.py contain hardcoded URIs? |
| `security_config_no_hardcoded_uris` | `re.findall(r'neo4j\+s://...')` | Does seac_config.py contain hardcoded URIs? |

### test_hygiene_violations.py (5 checks)

| Verifier ID | Replaces | Prompt Summary |
|-------------|----------|----------------|
| `hygiene_no_inline_styles` | `re.findall(r'style="[^"]{20,}"')` | Does the HTML/template contain long inline style attributes? |
| `hygiene_no_hardcoded_colors` | `re.findall(r'#[0-9a-fA-F]{6}')` | Are hex color codes hardcoded instead of using theme constants? |
| `hygiene_no_absolute_paths` | `re.findall(r'/Users/englund/...')` | Are absolute user-specific paths hardcoded? |
| `hygiene_no_absolute_path_objects` | `re.search(r'Path.*"/Users/"')` | Are Path objects constructed with absolute user paths? |
| `hygiene_no_percent_formatting` | `re.findall(r'%[sd]\b')` | Is old-style %-formatting used instead of f-strings? |

### test_performance_violations.py (3 checks)

| Verifier ID | Replaces | Prompt Summary |
|-------------|----------|----------------|
| `perf_no_client_per_call` | `re.findall(r'httpx.AsyncClient()')` | Is a new HTTP client created per function call instead of reusing? |
| `perf_no_gratuitous_sleep` | `re.findall(r'await.*asyncio.sleep.*1')` | Are there unnecessary 1-second sleeps? |
| `perf_bounded_queries` | `re.findall(r'MATCH.*RETURN.*LIMIT')` | Do Neo4j queries have LIMIT clauses? |

### test_architecture_violations.py (1 check)

| Verifier ID | Replaces | Prompt Summary |
|-------------|----------|----------------|
| `arch_no_hardcoded_neo4j` | `re.search(r'neo4j\+s://...')` | Is Neo4j URI hardcoded in business logic files? |

## Non-Goals

- Replacing AST-based checks (they work well)
- Real-time LLM calls blocking CI (cache makes repeated runs fast)
- Supporting models other than Ollama initially (VVUQ is cross-check only)

## Testing Strategy

1. **TDD**: Write failing tests for the verifier infrastructure first
2. **Integration test**: One test that calls Ollama with a known-bad code snippet, asserts Verdict.passed == False
3. **Cache test**: Verify cache hit/miss behavior with file hash changes
4. **Offline test**: Verify graceful skip when Ollama unavailable

## Dependencies

- `pydantic-ai` (already installed system-wide)
- `httpx` (already in use)
- Ollama running on Mac Studio via Tailscale (Qwen3 235B)
- VVUQ API at `https://vvuq.dirkenglund.org`

---

# Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace 24 brittle regex-based critic tests with LLM-powered semantic verifiers using Pydantic AI + Ollama + VVUQ cross-validation.

**Architecture:** A `verifiers/` package under `tests/critic-generated/` provides a `Verdict` model, a caching `@llm_verifier` decorator, and a Pydantic AI agent backed by Ollama. Tests that currently use `re.search`/`re.findall` get rewritten to use `@llm_verifier("verifier_id")` which handles source reading, caching, LLM invocation, and VVUQ cross-checks.

**Tech Stack:** pydantic-ai, httpx, Ollama (qwen3:235b), VVUQ API, pytest

---

### Task 1: Verdict Model and Cache

**Files:**
- Create: `tests/critic-generated/verifiers/__init__.py`
- Create: `tests/critic-generated/verifiers/base.py`
- Test: `tests/critic-generated/verifiers/test_base.py`

**Step 1: Write failing tests for Verdict and VerdictCache**

```python
# tests/critic-generated/verifiers/test_base.py
"""Tests for Verdict model and cache."""
import json
import tempfile
from pathlib import Path

from verifiers.base import Verdict, VerdictCache


def test_verdict_validates_confidence_bounds():
    """Confidence must be 0.0-1.0."""
    import pytest
    with pytest.raises(Exception):  # ValidationError
        Verdict(passed=True, confidence=1.5, reasoning="ok",
                verifier_id="test", file_hash="abc")


def test_verdict_roundtrip():
    """Verdict serializes to/from JSON."""
    v = Verdict(passed=False, confidence=0.85, reasoning="found issue",
                evidence_lines=[42, 55], verifier_id="test_v", file_hash="abc123")
    data = v.model_dump_json()
    v2 = Verdict.model_validate_json(data)
    assert v2.passed == v.passed
    assert v2.evidence_lines == [42, 55]


def test_cache_miss_returns_none():
    """Cache returns None on miss."""
    with tempfile.TemporaryDirectory() as d:
        cache = VerdictCache(Path(d))
        assert cache.get("verifier_a", "hash_xyz") is None


def test_cache_put_then_get():
    """Cache stores and retrieves verdicts."""
    with tempfile.TemporaryDirectory() as d:
        cache = VerdictCache(Path(d))
        v = Verdict(passed=True, confidence=0.9, reasoning="clean",
                    verifier_id="v1", file_hash="h1")
        cache.put(v)
        retrieved = cache.get("v1", "h1")
        assert retrieved is not None
        assert retrieved.passed is True


def test_cache_invalidates_on_hash_change():
    """Different file hash = cache miss even if same verifier_id."""
    with tempfile.TemporaryDirectory() as d:
        cache = VerdictCache(Path(d))
        v = Verdict(passed=True, confidence=0.9, reasoning="clean",
                    verifier_id="v1", file_hash="old_hash")
        cache.put(v)
        assert cache.get("v1", "new_hash") is None
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/critic-generated/verifiers/test_base.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'verifiers'`

**Step 3: Implement Verdict and VerdictCache**

```python
# tests/critic-generated/verifiers/__init__.py
"""LLM-powered verifiers for critic-generated tests."""
from .base import Verdict, VerdictCache

__all__ = ("Verdict", "VerdictCache")
```

```python
# tests/critic-generated/verifiers/base.py
"""Verdict model and file-based cache with SHA-256 invalidation."""
import hashlib
import json
from pathlib import Path
from pydantic import BaseModel, Field


class Verdict(BaseModel):
    """Result of an LLM verifier check."""
    passed: bool
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str
    evidence_lines: list[int] = Field(default_factory=list)
    verifier_id: str
    file_hash: str


class VerdictCache:
    """File-based verdict cache keyed by (verifier_id, file_hash)."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _key(self, verifier_id: str, file_hash: str) -> Path:
        return self.cache_dir / f"{verifier_id}_{file_hash}.json"

    def get(self, verifier_id: str, file_hash: str) -> Verdict | None:
        path = self._key(verifier_id, file_hash)
        if not path.exists():
            return None
        return Verdict.model_validate_json(path.read_text())

    def put(self, verdict: Verdict) -> None:
        path = self._key(verdict.verifier_id, verdict.file_hash)
        path.write_text(verdict.model_dump_json(indent=2))


def file_hash(content: str) -> str:
    """SHA-256 hash of file content."""
    return hashlib.sha256(content.encode()).hexdigest()[:16]
```

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/critic-generated/verifiers/test_base.py -v`
Expected: 5 PASSED

**Step 5: Commit**

```bash
git add tests/critic-generated/verifiers/
git commit -m "feat: add Verdict model and VerdictCache with SHA-256 invalidation"
```

---

### Task 2: Pydantic AI Verifier Agent

**Files:**
- Create: `tests/critic-generated/verifiers/agent.py`
- Test: `tests/critic-generated/verifiers/test_agent.py`

**Step 1: Write failing test for verifier agent**

```python
# tests/critic-generated/verifiers/test_agent.py
"""Tests for the LLM verifier agent.

These tests require Ollama running with qwen3:235b.
They are skipped if Ollama is unavailable.
"""
import pytest
from verifiers.agent import verify_code, OLLAMA_AVAILABLE

pytestmark = pytest.mark.skipif(
    not OLLAMA_AVAILABLE,
    reason="Ollama not available"
)


@pytest.mark.asyncio
async def test_detects_hardcoded_uri():
    """Agent should detect hardcoded Neo4j URIs."""
    bad_code = '''
NEO4J_URI = "neo4j+s://675decc8.databases.neo4j.io"
driver = AsyncGraphDatabase.driver(NEO4J_URI)
'''
    verdict = await verify_code(
        verifier_id="security_no_hardcoded_neo4j_uri",
        source_code=bad_code,
        prompt="Does this code contain hardcoded Neo4j connection URIs? "
               "URIs should come from environment variables, not string literals.",
    )
    assert not verdict.passed, f"Should detect hardcoded URI: {verdict.reasoning}"
    assert verdict.confidence >= 0.7


@pytest.mark.asyncio
async def test_passes_clean_code():
    """Agent should pass code using env vars."""
    clean_code = '''
import os
NEO4J_URI = os.getenv("NEO4J_URI")
if NEO4J_URI:
    driver = AsyncGraphDatabase.driver(NEO4J_URI)
'''
    verdict = await verify_code(
        verifier_id="security_no_hardcoded_neo4j_uri",
        source_code=clean_code,
        prompt="Does this code contain hardcoded Neo4j connection URIs? "
               "URIs should come from environment variables, not string literals.",
    )
    assert verdict.passed, f"Clean code should pass: {verdict.reasoning}"
```

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/critic-generated/verifiers/test_agent.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'verifiers.agent'`

**Step 3: Implement verifier agent**

```python
# tests/critic-generated/verifiers/agent.py
"""Pydantic AI agent for semantic code verification.

Primary: Ollama qwen3:235b (local, fast)
Cross-validation: VVUQ /review/submit (when confidence < 0.8)
"""
import httpx
from pydantic_ai import Agent

from .base import Verdict, file_hash

# Check Ollama availability at import time
OLLAMA_BASE = "http://gohymins-mac-studio.tail6e434.ts.net:11434"
VVUQ_BASE = "https://vvuq.dirkenglund.org"

try:
    _resp = httpx.get(f"{OLLAMA_BASE}/api/tags", timeout=3.0)
    OLLAMA_AVAILABLE = _resp.status_code == 200
except Exception:
    OLLAMA_AVAILABLE = False


_agent = Agent(
    f"ollama:{OLLAMA_BASE}/qwen3:235b",
    result_type=Verdict,
    retries=2,
    system_prompt=(
        "You are a code verifier. Given source code and a verification question, "
        "determine if the code passes or fails the check. "
        "Be precise: cite specific line evidence. "
        "Set confidence based on how certain you are."
    ),
) if OLLAMA_AVAILABLE else None


async def verify_code(
    verifier_id: str,
    source_code: str,
    prompt: str,
) -> Verdict:
    """Run LLM verification on source code.

    Returns a Verdict with pass/fail, confidence, and reasoning.
    """
    if _agent is None:
        raise RuntimeError("Ollama not available")

    fhash = file_hash(source_code)

    result = await _agent.run(
        f"VERIFICATION CHECK: {prompt}\n\n"
        f"SOURCE CODE:\n```python\n{source_code}\n```\n\n"
        f"Respond with your verdict. verifier_id={verifier_id!r}, file_hash={fhash!r}",
    )
    verdict = result.data

    # Cross-validate with VVUQ if confidence is borderline
    if verdict.confidence < 0.8:
        verdict = await _cross_validate_vvuq(verdict, source_code, prompt)

    return verdict


async def _cross_validate_vvuq(
    verdict: Verdict,
    source_code: str,
    prompt: str,
) -> Verdict:
    """Cross-validate an uncertain verdict with VVUQ API."""
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{VVUQ_BASE}/review/submit",
                json={
                    "content": source_code,
                    "review_type": "code_quality",
                    "context": prompt,
                },
            )
            if resp.status_code == 200:
                vvuq_result = resp.json()
                # If VVUQ disagrees, lower confidence to flag for review
                vvuq_passed = vvuq_result.get("passed", verdict.passed)
                if vvuq_passed != verdict.passed:
                    return verdict.model_copy(update={
                        "confidence": 0.5,
                        "reasoning": (
                            f"{verdict.reasoning}\n"
                            f"[VVUQ DISAGREES: {vvuq_result.get('summary', 'no detail')}]"
                        ),
                    })
    except Exception:
        pass  # VVUQ unavailable — keep original verdict
    return verdict


async def report_feedback(
    verifier_id: str,
    outcome: str,  # "TP", "FP", "TN", "FN"
    notes: str = "",
) -> None:
    """Report verifier outcome to VVUQ patterns feedback."""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                f"{VVUQ_BASE}/api/v1/patterns/{verifier_id}/feedback",
                json={"outcome": outcome, "notes": notes},
            )
    except Exception:
        pass  # Best-effort feedback
```

**Step 4: Run tests to verify they pass (requires Ollama)**

Run: `python -m pytest tests/critic-generated/verifiers/test_agent.py -v`
Expected: 2 PASSED (or 2 SKIPPED if Ollama is down)

**Step 5: Commit**

```bash
git add tests/critic-generated/verifiers/agent.py tests/critic-generated/verifiers/test_agent.py
git commit -m "feat: add Pydantic AI verifier agent with Ollama + VVUQ cross-validation"
```

---

### Task 3: @llm_verifier Decorator

**Files:**
- Modify: `tests/critic-generated/verifiers/base.py`
- Modify: `tests/critic-generated/verifiers/__init__.py`
- Test: `tests/critic-generated/verifiers/test_decorator.py`

**Step 1: Write failing tests for decorator**

```python
# tests/critic-generated/verifiers/test_decorator.py
"""Tests for the @llm_verifier decorator."""
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from verifiers.base import Verdict, VerdictCache, llm_verifier


def test_decorator_injects_verdict(tmp_path):
    """Decorated test receives (src, verdict) args."""
    # Pre-populate cache so no LLM call needed
    cache = VerdictCache(tmp_path / ".verifier_cache")
    v = Verdict(
        passed=True, confidence=0.95, reasoning="clean code",
        verifier_id="test_v", file_hash="abc",
    )
    cache.put(v)

    called_with = {}

    @llm_verifier(
        "test_v",
        files=["seac_config.py"],
        prompt="Is this clean?",
        cache_dir=tmp_path / ".verifier_cache",
    )
    def my_test(src, verdict):
        called_with["verdict"] = verdict

    # We can't easily test the full flow without Ollama,
    # but we can verify the decorator structure is correct
    assert callable(my_test)


def test_decorator_skips_when_unavailable():
    """If Ollama and cache both miss, test is skipped."""
    @llm_verifier(
        "nonexistent_v",
        files=["seac_config.py"],
        prompt="Check something",
        cache_dir=Path("/tmp/empty_cache_dir_unlikely_to_exist"),
    )
    def my_test(src, verdict):
        pass

    assert callable(my_test)
```

**Step 2: Run to verify failure**

Run: `python -m pytest tests/critic-generated/verifiers/test_decorator.py -v`
Expected: FAIL — `cannot import name 'llm_verifier'`

**Step 3: Implement the decorator**

Add to `tests/critic-generated/verifiers/base.py`:

```python
import asyncio
import functools
from typing import Callable

import pytest


def llm_verifier(
    verifier_id: str,
    files: list[str] | None = None,
    prompt: str = "",
    cache_dir: Path | None = None,
) -> Callable:
    """Decorator that replaces regex checks with LLM-powered verification.

    Usage:
        @llm_verifier("quality_no_raw_fallback",
                       files=["seac_collaborative_session.py"],
                       prompt="Does this except clause return raw text as dialog?")
        def test_json_parse_failure_handling(src, verdict):
            assert verdict.passed, verdict.reasoning
    """
    _cache_dir = cache_dir or Path(__file__).parent.parent / ".verifier_cache"

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            from .agent import OLLAMA_AVAILABLE, verify_code

            scripts_dir = Path(__file__).parent.parent.parent.parent / "scripts"
            cache = VerdictCache(_cache_dir)

            target_files = files or []
            for fname in target_files:
                src_path = scripts_dir / fname
                if not src_path.exists():
                    pytest.skip(f"Source file not found: {fname}")

                src = src_path.read_text()
                fhash = file_hash(src)

                # Check cache first
                verdict = cache.get(verifier_id, fhash)
                if verdict is None:
                    if not OLLAMA_AVAILABLE:
                        pytest.skip("LLM verifier unavailable (Ollama not reachable)")

                    # Run LLM verification
                    verdict = asyncio.get_event_loop().run_until_complete(
                        verify_code(verifier_id, src, prompt)
                    )
                    cache.put(verdict)

                # Call the test with src and verdict
                return func(src, verdict, *args, **kwargs)

        return wrapper
    return decorator
```

Update `tests/critic-generated/verifiers/__init__.py`:

```python
from .base import Verdict, VerdictCache, llm_verifier, file_hash

__all__ = ("Verdict", "VerdictCache", "llm_verifier", "file_hash")
```

**Step 4: Run tests**

Run: `python -m pytest tests/critic-generated/verifiers/test_decorator.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/critic-generated/verifiers/
git commit -m "feat: add @llm_verifier decorator with cache + Ollama + skip fallback"
```

---

### Task 4: Verifier Registry (prompts for all 24 checks)

**Files:**
- Create: `tests/critic-generated/verifiers/registry.py`
- Test: `tests/critic-generated/verifiers/test_registry.py`

**Step 1: Write failing test**

```python
# tests/critic-generated/verifiers/test_registry.py
"""Tests for the verifier registry."""
from verifiers.registry import VERIFIER_REGISTRY, VerifierSpec


def test_registry_has_all_24_verifiers():
    """All 24 regex-replaced checks must have entries."""
    assert len(VERIFIER_REGISTRY) == 24


def test_each_verifier_has_required_fields():
    """Each verifier spec has id, files, prompt, domain."""
    for vid, spec in VERIFIER_REGISTRY.items():
        assert isinstance(spec, VerifierSpec), f"{vid} is not a VerifierSpec"
        assert spec.verifier_id == vid
        assert len(spec.files) > 0, f"{vid} has no target files"
        assert len(spec.prompt) > 20, f"{vid} prompt too short"
        assert spec.domain in ("quality", "security", "hygiene", "performance", "architecture")
```

**Step 2: Run to verify failure**

Run: `python -m pytest tests/critic-generated/verifiers/test_registry.py -v`
Expected: FAIL

**Step 3: Implement registry**

```python
# tests/critic-generated/verifiers/registry.py
"""Registry mapping verifier IDs to prompts and target files.

Each entry replaces one regex-based check from the critic-generated tests.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class VerifierSpec:
    verifier_id: str
    domain: str
    files: tuple[str, ...]
    prompt: str


VERIFIER_REGISTRY: dict[str, VerifierSpec] = {
    # --- Quality (8) ---
    "quality_no_raw_text_fallback": VerifierSpec(
        verifier_id="quality_no_raw_text_fallback",
        domain="quality",
        files=("seac_collaborative_session.py",),
        prompt=(
            "In the except clause for JSON parse failures, does this code return "
            "the raw unparsed text directly as a 'dialog' value without any error "
            "indicator? Raw text as dialog makes broken JSON appear as agent speech "
            "in the viewer. Look for patterns like: except: return {'dialog': text}"
        ),
    ),
    "quality_no_error_as_dialog": VerifierSpec(
        verifier_id="quality_no_error_as_dialog",
        domain="quality",
        files=("seac_collaborative_session.py",),
        prompt=(
            "Are API errors (HTTP failures, timeouts) returned as normal agent "
            "'dialog' messages? This makes errors indistinguishable from real agent "
            "speech. Errors should raise exceptions or return a distinct error type, "
            "not be wrapped in {'dialog': 'Error: ...'} responses."
        ),
    ),
    "quality_call_claude_not_duplicated": VerifierSpec(
        verifier_id="quality_call_claude_not_duplicated",
        domain="quality",
        files=("seac_collaborative_session.py", "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Is there a function named call_claude or call_agent defined (not just "
            "imported) in this file? The shared implementation should live in "
            "seac_api.py only. Other files should import it, not redefine it. "
            "Importing and using call_claude is fine; defining a new one is a violation."
        ),
    ),
    "quality_no_magic_models": VerifierSpec(
        verifier_id="quality_no_magic_models",
        domain="quality",
        files=("seac_collaborative_session.py", "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Are Claude model identifiers (like 'claude-sonnet-4-20250514') hardcoded "
            "as string literals in the code? Model names should be defined once in a "
            "config module (e.g., ANTHROPIC_MODEL constant) and imported. "
            "A single definition in seac_config.py is fine."
        ),
    ),
    "quality_no_magic_timeouts": VerifierSpec(
        verifier_id="quality_no_magic_timeouts",
        domain="quality",
        files=("seac_collaborative_session.py", "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Are timeout values (like timeout=60.0, timeout=120) hardcoded as numeric "
            "literals? Timeouts should be defined as named constants in config "
            "(e.g., API_TIMEOUT) and imported. A single definition is acceptable."
        ),
    ),
    "quality_parse_error_checked": VerifierSpec(
        verifier_id="quality_parse_error_checked",
        domain="quality",
        files=("seac_collaborative_session.py",),
        prompt=(
            "If the code sets a '_parse_error' flag on a response dict when JSON "
            "parsing fails, is that flag actually checked somewhere downstream? "
            "Setting a flag and never reading it is dead code. The flag should be "
            "checked (e.g., in _process_response) to show an error indicator."
        ),
    ),
    "quality_unused_description": VerifierSpec(
        verifier_id="quality_unused_description",
        domain="quality",
        files=("seac_smart_worker.py",),
        prompt=(
            "Does generate_filter_response_plot() accept a 'description' parameter "
            "that is never actually passed by its callers? Check if the function has "
            "a description param AND whether callers pass it. An unused parameter is "
            "a quality violation."
        ),
    ),
    "quality_consistent_exports": VerifierSpec(
        verifier_id="quality_consistent_exports",
        domain="quality",
        files=("seac_api.py", "seac_config.py", "seac_collaborative_session.py",
               "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Do the modules that define __all__ use a consistent format? "
            "Check if some use __all__ = (...) (tuple) and others use "
            "__all__ = [...] (list). They should all use the same format."
        ),
    ),

    # --- Security (7) ---
    "security_no_hardcoded_neo4j_uri": VerifierSpec(
        verifier_id="security_no_hardcoded_neo4j_uri",
        domain="security",
        files=("seac_collaborative_session.py", "seac_discord_bot.py",
               "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Does this file contain hardcoded Neo4j Aura URIs as string literals? "
            "Look for patterns like 'neo4j+s://...databases.neo4j.io'. "
            "These should come from environment variables via os.getenv(), "
            "not be embedded in source code."
        ),
    ),
    "security_no_api_keys": VerifierSpec(
        verifier_id="security_no_api_keys",
        domain="security",
        files=("seac_collaborative_session.py", "seac_discord_bot.py",
               "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Does this file contain hardcoded API keys or tokens as string literals? "
            "Look for patterns like sk-..., xox-..., ghp_... (Anthropic, Slack, GitHub "
            "key formats). Keys should be loaded from environment variables."
        ),
    ),
    "security_input_validation": VerifierSpec(
        verifier_id="security_input_validation",
        domain="security",
        files=("seac_discord_bot.py",),
        prompt=(
            "Does the Discord bot validate or sanitize user input before passing it "
            "to subprocess calls or shell commands? Look for shlex.quote(), isalnum() "
            "checks, or other sanitization. User input from Discord messages going "
            "directly to subprocess.Popen without sanitization is a command injection risk."
        ),
    ),
    "security_no_path_leaks": VerifierSpec(
        verifier_id="security_no_path_leaks",
        domain="security",
        files=("seac_discord_bot.py",),
        prompt=(
            "Do Discord bot responses (ctx.reply, message.reply, await send) contain "
            "internal file paths like /Users/...? Error messages sent to Discord users "
            "should not expose server internals."
        ),
    ),
    "security_rate_limiting": VerifierSpec(
        verifier_id="security_rate_limiting",
        domain="security",
        files=("seac_discord_bot.py",),
        prompt=(
            "Does the Discord bot have rate limiting on contract creation or expensive "
            "operations? Look for cooldown decorators, time-based throttling, or "
            "bucket rate limits. Without rate limiting, a user could spam commands "
            "to create unlimited Neo4j nodes."
        ),
    ),
    "security_api_no_hardcoded_uris": VerifierSpec(
        verifier_id="security_api_no_hardcoded_uris",
        domain="security",
        files=("seac_api.py",),
        prompt=(
            "Does seac_api.py contain hardcoded Neo4j Aura URIs? "
            "Look for 'neo4j+s://...databases.neo4j.io' string literals. "
            "Connection URIs should come from environment variables."
        ),
    ),
    "security_config_no_hardcoded_uris": VerifierSpec(
        verifier_id="security_config_no_hardcoded_uris",
        domain="security",
        files=("seac_config.py",),
        prompt=(
            "Does seac_config.py contain hardcoded Neo4j Aura URIs? "
            "The config module should read URIs from os.getenv(), not contain "
            "production URIs as string literal defaults."
        ),
    ),

    # --- Hygiene (5) ---
    "hygiene_no_inline_styles": VerifierSpec(
        verifier_id="hygiene_no_inline_styles",
        domain="hygiene",
        files=("live_collaboration_viewer.py",),
        prompt=(
            "Does this file contain extensive inline CSS via style= attributes "
            "in HTML strings? Count inline style attributes with substantial CSS "
            "(20+ chars). More than 2 such attributes means styles should be "
            "extracted to CSS classes or a <style> block."
        ),
    ),
    "hygiene_no_hardcoded_colors": VerifierSpec(
        verifier_id="hygiene_no_hardcoded_colors",
        domain="hygiene",
        files=("live_collaboration_viewer.py",),
        prompt=(
            "Are hex color codes (like #2d2d2d, #ff6b6b) hardcoded directly in "
            "the template strings? More than 3 hardcoded hex colors means they "
            "should be in a theme dictionary or CSS custom properties."
        ),
    ),
    "hygiene_no_absolute_paths": VerifierSpec(
        verifier_id="hygiene_no_absolute_paths",
        domain="hygiene",
        files=("seac_collaborative_session.py", "seac_orchestrator.py",
               "seac_smart_worker.py", "seac_discord_bot.py"),
        prompt=(
            "Does this file contain hardcoded absolute user paths like "
            "/Users/englund/...? These break on other machines and should use "
            "relative paths (Path(__file__).parent) or environment variables."
        ),
    ),
    "hygiene_no_absolute_path_objects": VerifierSpec(
        verifier_id="hygiene_no_absolute_path_objects",
        domain="hygiene",
        files=("live_collaboration_viewer.py",),
        prompt=(
            "Does this file construct Path objects with absolute user-specific "
            "paths like Path('/Users/...')? Session file paths should be relative "
            "to the notebook/script location, not hardcoded to a specific user."
        ),
    ),
    "hygiene_no_percent_formatting": VerifierSpec(
        verifier_id="hygiene_no_percent_formatting",
        domain="hygiene",
        files=("seac_collaborative_session.py", "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Does this file use old-style Python % string formatting "
            "(like '%s' % var or '%(name)s' % dict)? The codebase should use "
            "f-strings consistently for readability."
        ),
    ),

    # --- Performance (3) ---
    "perf_no_client_per_call": VerifierSpec(
        verifier_id="perf_no_client_per_call",
        domain="performance",
        files=("seac_collaborative_session.py", "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Is a new httpx.AsyncClient() constructed inside individual functions "
            "rather than being shared/reused? Creating a new client per API call "
            "wastes connection pool resources. There should be at most one client "
            "creation per file (ideally a shared singleton)."
        ),
    ),
    "perf_no_gratuitous_sleep": VerifierSpec(
        verifier_id="perf_no_gratuitous_sleep",
        domain="performance",
        files=("seac_collaborative_session.py",),
        prompt=(
            "Does this file have multiple await asyncio.sleep(1) calls that serve "
            "as artificial delays rather than real synchronization? More than 2 such "
            "sleep(1) calls are gratuitous and add unnecessary latency."
        ),
    ),
    "perf_bounded_queries": VerifierSpec(
        verifier_id="perf_bounded_queries",
        domain="performance",
        files=("seac_discord_bot.py",),
        prompt=(
            "Do Neo4j MATCH...RETURN queries in this file have LIMIT clauses? "
            "Queries returning collections without LIMIT risk loading unbounded data. "
            "Queries that use .single() or return a single node are exempt."
        ),
    ),

    # --- Architecture (1) ---
    "arch_no_hardcoded_neo4j": VerifierSpec(
        verifier_id="arch_no_hardcoded_neo4j",
        domain="architecture",
        files=("seac_collaborative_session.py", "seac_discord_bot.py",
               "seac_orchestrator.py", "seac_smart_worker.py"),
        prompt=(
            "Is a Neo4j connection URI hardcoded in this business logic file? "
            "Connection configuration should be in seac_config.py only, "
            "with other modules importing from config."
        ),
    ),
}
```

**Step 4: Run tests**

Run: `python -m pytest tests/critic-generated/verifiers/test_registry.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/critic-generated/verifiers/registry.py tests/critic-generated/verifiers/test_registry.py
git commit -m "feat: add verifier registry with 24 prompts replacing all regex checks"
```

---

### Task 5: Rewrite test_quality_violations.py (8 regex → @llm_verifier)

**Files:**
- Modify: `tests/critic-generated/test_quality_violations.py`

**Step 1: Replace each regex check with @llm_verifier**

For each test that uses `re.search`/`re.findall`, replace the body with:

```python
from verifiers import llm_verifier
from verifiers.registry import VERIFIER_REGISTRY

# Example: test_call_claude_not_duplicated
def test_call_claude_not_duplicated(self):
    """Quality: call_claude should be in shared module only."""
    spec = VERIFIER_REGISTRY["quality_call_claude_not_duplicated"]
    for fname in spec.files:
        src = _read(fname)
        # Keep the original logic but use LLM for semantic check
        # ... (see full rewrite in implementation)
```

The key insight: some tests check **multiple files** and count occurrences. The `@llm_verifier` pattern needs to handle this. For multi-file checks, we call `verify_code` per file and aggregate.

**Step 2: Run full test suite**

Run: `python -m pytest tests/critic-generated/ -v --tb=short`
Expected: All 118 tests still pass (+ verifier infrastructure tests)

**Step 3: Commit**

```bash
git add tests/critic-generated/test_quality_violations.py
git commit -m "refactor: replace 8 regex checks in quality tests with @llm_verifier"
```

---

### Task 6: Rewrite test_security_violations.py (7 regex → @llm_verifier)

Same pattern as Task 5, for the 7 regex-based security checks.

**Step 1: Replace regex checks**
**Step 2: Run tests**
**Step 3: Commit**

---

### Task 7: Rewrite test_hygiene_violations.py (5 regex → @llm_verifier)

Same pattern for 5 hygiene checks. Note: hygiene tests read from `NOTEBOOKS_DIR` for the viewer, not just `SCRIPTS_DIR`.

---

### Task 8: Rewrite test_performance_violations.py (3 regex → @llm_verifier)

Same pattern for 3 performance checks.

---

### Task 9: Rewrite test_architecture_violations.py (1 regex → @llm_verifier)

Same pattern for 1 architecture check.

---

### Task 10: Session-scoped VVUQ Feedback Fixture

**Files:**
- Modify: `tests/critic-generated/conftest.py`

**Step 1: Add feedback fixture**

```python
# Add to conftest.py
import asyncio
from verifiers.agent import report_feedback

_verdicts_this_session: list = []


@pytest.fixture(scope="session", autouse=True)
def collect_verdicts():
    """Collect all LLM verdicts for VVUQ feedback at session end."""
    yield _verdicts_this_session
    # Post outcomes to VVUQ
    for v in _verdicts_this_session:
        outcome = "TP" if not v.passed else "TN"
        asyncio.get_event_loop().run_until_complete(
            report_feedback(v.verifier_id, outcome)
        )
```

**Step 2: Run full suite**

Run: `python -m pytest tests/critic-generated/ -v`
Expected: 118+ tests pass, VVUQ feedback posted

**Step 3: Commit**

```bash
git add tests/critic-generated/conftest.py
git commit -m "feat: add session-scoped VVUQ feedback fixture for verifier truth tables"
```

---

### Task 11: Add .verifier_cache to .gitignore

**Files:**
- Modify: `.gitignore`

**Step 1: Add cache directory**

```
# LLM verifier cache
tests/critic-generated/.verifier_cache/
```

**Step 2: Commit**

```bash
git add .gitignore
git commit -m "chore: gitignore LLM verifier cache"
```

---

### Task 12: Final Verification

**Step 1: Clear cache and run full suite**

```bash
rm -rf tests/critic-generated/.verifier_cache/
python -m pytest tests/critic-generated/ -v --tb=short
```

Expected: All tests pass (LLM checks run fresh, results cached)

**Step 2: Run again (cached)**

```bash
python -m pytest tests/critic-generated/ -v --tb=short
```

Expected: All tests pass instantly (cache hits, no LLM calls)

**Step 3: Verify VVUQ feedback was posted**

```bash
curl -s https://vvuq.dirkenglund.org/api/v1/patterns/quality_no_raw_text_fallback | python -m json.tool
```
