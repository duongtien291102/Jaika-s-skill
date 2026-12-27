# Negative Space Playbooks & Templates

Use these domain-specific templates when applying `negative-space-thinking`.

---

## 1. Tool & MCP Schema Playbook

Overlapping tool descriptions are the #1 cause of wrong tool calls in agent harnesses. Define the negative space of every tool explicitly.

### Template: High-Signal Tool Description
```json
{
  "name": "get_order_status",
  "description": "Fetch live shipment and delivery status for an existing order ID. Do NOT call this tool for refunds, returns, cancellations, or billing disputes — use `process_return` or `escalate_billing_ticket` instead. Do NOT guess an `order_id` if the user has not provided one; ask the user first.",
  "parameters": {
    "type": "object",
    "properties": {
      "order_id": {
        "type": "string",
        "description": "Exact order identifier (e.g., 'ORD-98231'). Must come from user input or prior lookup."
      },
      "include_line_items": {
        "type": "boolean",
        "description": "Optional. Defaults to false when omitted."
      }
    },
    "required": ["order_id"]
  }
}
```

### Tool Schema Anti-Patterns (What NOT to Do)
* **Over-requiring parameters:** Marking optional filters as `required` forces the LLM to hallucinate placeholder values.
* **Broad catch-all tools:** Prefer `send_approved_draft(draft_id)` over `send_arbitrary_email(to, body)` when external side effects exist.
* **Opaque error strings:** Return actionable negative feedback (`"Error: file is read-only; do not retry write—ask user or read instead"`) rather than raw stack traces.

---

## 2. Agent Harness & System Architecture Spec ("The Page of Prohibitions")

Design docs that list features quickly go stale; a 1-page list of architectural prohibitions prevents long-term drift.

### Template: Architectural Negative-Space Spec
```markdown
# Component Boundary: [Component Name]

## Owns (Positive Space)
- [1-3 concise responsibilities]

## Explicitly Does NOT Own (Negative Space)
- Does NOT execute or retry downstream jobs directly (emits events only).
- Does NOT mutate user state without an explicit idempotency key.
- Does NOT poll external services in a loop.
- Does NOT swallow upstream errors into default/empty success responses.

## Prohibited Dependencies & Side Effects
- Must NEVER import from `[restricted_layer]`.
- Must NEVER perform network I/O or read environment variables directly inside pure domain functions.
```

---

## 3. Agent Memory & Context Governance Playbook

Unbounded memory degrades signal-to-noise ratio and bloats per-turn token costs. Sculpt memory by what is excluded.

### Template: Memory Negative-Space Policy
* **Never Store:**
  * Credentials, tokens, API keys, `.env` values, or PII.
  * Raw source files, full git logs, build outputs, or ephemeral diffs (query the repo directly instead).
  * Session diary noise (*"Today we refactored X"*).
* **Admission Test:** *"If deleting this memory entry would not measurably cause a future regression, do not write it."*
* **Separation of Lifetimes:** Never mix permanent project invariants (*rules*) with temporary task state (*TTL notes*), or expired deadlines will poison future turns.

---

## 4. Negative-Space Software & Contracts Playbook

Inspired by formal verification and contract-driven languages (such as Rattle, Rust type-state, TypeScript branded types, or Python Pydantic/Deal contracts), prove what critical code **cannot** do:

| Guarantee Category | Negative-Space Contract | Implementation Pattern |
| :--- | :--- | :--- |
| **Effect / Syscall Absence** | *"Never makes network calls or writes outside `/sandbox`"* | Separate pure core logic from I/O shell; pass restricted file/capability handles instead of global paths. |
| **Patch Locality** | *"For all inputs outside feature X, output bytes match v1 identically"* | Snapshot/differential tests over unchanged domains; avoid touching shared helpers unless required. |
| **Total Termination & No Panic** | *"Never panics, throws unhandled exceptions, or loops infinitely"* | Bounded iteration limits, exhaustive pattern matching, explicit `Result<T, E>` error returns. |
| **Unrepresentable Invalid State** | *"An unverified user token can never reach a privileged query"* | Parse, don't validate: transform raw strings into distinct verified types at the boundary. |
