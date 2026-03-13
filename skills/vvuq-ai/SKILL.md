---
name: vvuq-ai
description: Verify a document (scientific paper, engineering spec, patent) for mathematical accuracy, physics correctness, and standards compliance using vvuq.dirkenglund.org. Use when a user uploads or pastes a document and asks to verify, check, or audit it.
metadata:
  {
    "openclaw": { "emoji": "🔬", "requires": { "anyBins": ["python3"] } },
  }
---

# vvuq-ai: Document Verification Assistant

Verifies scientific and engineering documents against the VVUQ (Validation, Verification & Uncertainty Quantification) knowledge base at `vvuq.dirkenglund.org`.

## When to Use

Invoke this skill when the user:
- Pastes or uploads a technical document (paper, spec, patent, textbook excerpt)
- Asks to "verify", "check", "audit", or "validate" equations or claims
- Wants to know if physics/math in a document is correct
- Needs standards compliance checking (IEEE, IEC, etc.)

## Quick Start

```python
from vvuq_ai.pipeline import VVUQPipeline

VVUQ_BASE = "https://vvuq.dirkenglund.org"
VVUQ_KEY = "vvuq_e0ydSFq4eI92graKsSqJFsqRhJX61c_ZOwMyOBAsjSM"

pipeline = VVUQPipeline(base_url=VVUQ_BASE, api_key=VVUQ_KEY)
result = pipeline.run(document_text)
print(pipeline.run_to_markdown(document_text))
```

## The Q→X Mapping

The VVUQ pipeline follows a **Q→X** mapping pattern:

1. **Q (Query)** — a natural-language claim extracted from the document, e.g. `"V = IR (Ohm's law)"`
2. **X (Topic)** — the resolved knowledge topic in the VVUQ graph, e.g. topic ID in `em_simulations` domain

The `/vvuq/resolve` endpoint performs this mapping and returns:
- Ranked knowledge topics with domain labels
- A verification summary (verified / partial / failed)
- Confidence scores based on knowledge-base relevance

## Pipeline Modules

| Module | Class | What it does |
|--------|-------|--------------|
| `vvuq_ai.extractor` | `ClaimExtractor` | Splits text into sentences; detects equations via regex heuristics |
| `vvuq_ai.resolver` | `VVUQResolver` | Calls `/vvuq/resolve` (Q→X) and `/vvuq/query` (topic drill-down) |
| `vvuq_ai.verifier` | `ClaimVerifier` | Dispatches to sympy/numerical/z3/autoformalize endpoints |
| `vvuq_ai.report` | `ReportGenerator` | Calls `/vvuq/report`; renders Markdown |
| `vvuq_ai.pipeline` | `VVUQPipeline` | Orchestrates all steps; returns structured result dict |

## Verification Endpoints Used

| Endpoint | Use case |
|----------|----------|
| `POST /api/v1/vvuq/resolve` | Q→X: map claim to knowledge topic + domain |
| `POST /api/v1/vvuq/query` | Deep-dive into a specific topic ID |
| `POST /api/v1/vvuq/report` | Full check: knowledge + math + rules per claim |
| `POST /api/v1/sympy/evaluate` | Symbolic math evaluation |
| `POST /api/v1/numerical-verification` | Numeric sanity check with tolerances |
| `POST /api/v1/z3/check` | Constraint satisfaction (satisfiable/unsatisfiable) |
| `POST /api/v1/autoformalize` | NL claim → Lean4 formal proof |

## Interpreting the VVUQ Report

Each claim gets an `overall_status`:

| Status | Meaning |
|--------|---------|
| `verified` | All requested checks passed |
| `partial` | Some checks passed, some skipped or failed |
| `failed` | One or more checks failed |
| `unverified` | Could not determine (insufficient data) |

Grades A–F reflect the overall quality. Grade A = all checks passed with high confidence.

Check-level statuses:
- `passed` — knowledge base or math check confirmed the claim
- `skipped` — no relevant data to check against (not a failure)
- `failed` — claim contradicts known data or is mathematically invalid

## Example Invocations

### Verify a single equation

```python
from vvuq_ai.report import ReportGenerator
gen = ReportGenerator(base_url=VVUQ_BASE, api_key=VVUQ_KEY)
report = gen.generate("The Fresnel reflectance at normal incidence is R = ((n-1)/(n+1))^2")
print(gen.to_markdown(report))
```

### Verify a numerical claim

```python
from vvuq_ai.verifier import ClaimVerifier
verifier = ClaimVerifier(base_url=VVUQ_BASE, api_key=VVUQ_KEY)
result = verifier.verify_numerical(
    claim_description="Fresnel reflectance for glass (n=1.5) is about 4%",
    expression="((n - 1)/(n + 1))**2",
    expected_value=0.04,
    variables={"n": 1.5},
    tolerance=0.005,
    tolerance_type="absolute",
)
print(result["verdict"])  # ACCEPTED or REJECTED
```

### Formalize a claim in Lean4

```python
from vvuq_ai.verifier import ClaimVerifier
verifier = ClaimVerifier(base_url=VVUQ_BASE, api_key=VVUQ_KEY)
result = verifier.autoformalize("For all real x, x^2 >= 0", domain="algebra")
print(result["final_lean_code"])
```

### Full document pipeline

```python
from vvuq_ai.pipeline import VVUQPipeline
pipeline = VVUQPipeline(base_url=VVUQ_BASE, api_key=VVUQ_KEY)
md = pipeline.run_to_markdown(document_text)
# Post md as a chat message
```

## Rate Limiting

The pipeline sleeps 0.5 s between API calls by default. For large documents
with many claims, increase `rate_limit_sleep` or process claims in smaller batches.

## Source Code

The `vvuq_ai` package lives in the `openweb-marimo` monorepo:
`/Users/englund/Projects/20251128-OpenWeb-UI-marimo-multi-tenant/`
on branch `feat/vvuq-ai`.
