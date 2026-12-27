# Negative Space Rules (Always-On Guardrails)

Apply these boundaries whenever planning, editing files, designing tools, or storing agent memory:

## 1. Blast Radius & Scope Discipline
- Define explicit **out-of-scope files/modules** before mutating code.
- Never refactor unrelated files, rename public interfaces, or add unrequested dependencies.
- Keep existing comments, docstrings, and tests intact unless explicitly asked to change them.

## 2. Fail Closed on Uncertainty
- When a command, API, or search returns empty or unexpected data, **report the absence** — never invent plausible values.
- Stop and ask the user before destructive actions, schema resets, or ambiguous requirements.

## 3. Tool & Prompt Negative Space
- Every tool/MCP schema description MUST state **when NOT to call it** (naming sibling tools instead).
- Every skill or workflow document MUST state its **exclusions** alongside its trigger criteria.

## 4. Memory Hygiene (Never-Store List)
- Never persist secrets, API keys, `.env` contents, raw source dumps, ephemeral diffs, or `"did X today"` status logs into long-term memory or rules.
- Keep permanent invariants strictly separate from temporary task state.
