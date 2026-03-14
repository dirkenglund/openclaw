---
name: marimo-notebook
description: Fetch, review, and discuss marimo notebooks from the shared notebook workspace. Use when a user asks to review, explain, check, or discuss a notebook, or when they reference a .py notebook file.
---

# Marimo Notebook Access

Read and review marimo notebooks from the shared workspace.

## When to use

- User asks to "review", "explain", "check", or "look at" a notebook
- User references a `.py` file that is a marimo notebook
- User asks about code in their notebook workspace

## API

The marimo proxy runs at `http://localhost:8001` and requires HMAC auth.

### List notebooks

```bash
USER_ID="<user-id>"
SIG=$(python3 -c "import hmac,hashlib; print(hmac.new(b'${WEBUI_SECRET_KEY}', b'${USER_ID}', hashlib.sha256).hexdigest())")

curl -s -X POST http://localhost:8001/list_notebooks \
  -H "Content-Type: application/json" \
  -H "X-Internal-User-Id: ${USER_ID}" \
  -H "X-Internal-Service-Auth: ${SIG}" \
  -d '{"include_shared": true}'
```

### Get notebook content

```bash
curl -s -X POST http://localhost:8001/get_notebook_content \
  -H "Content-Type: application/json" \
  -H "X-Internal-User-Id: ${USER_ID}" \
  -H "X-Internal-Service-Auth: ${SIG}" \
  -d '{"notebook_name": "NOTEBOOK_NAME", "shared": false}'
```

Note: `notebook_name` should NOT include the `.py` extension.

## Environment

- `WEBUI_SECRET_KEY`: HMAC secret for auth (available in the agent environment)
- The marimo editor URL is set via `MARIMO_STUDIO_URL` env var
- Notebooks are Python files using the `marimo` library

## Workflow

1. If the user names a specific notebook, fetch it directly
2. If unclear which notebook, list available notebooks first and ask
3. After fetching, provide a thoughtful review covering:
   - Purpose and structure
   - Code quality and potential issues
   - Suggestions for improvement
4. If the user is in the split-screen workspace, the notebook is likely the one they're currently viewing

## Notes

- Shared notebooks are in the `shared/` directory (set `"shared": true`)
- User notebooks are private per user
- The proxy validates notebook names to prevent path traversal
