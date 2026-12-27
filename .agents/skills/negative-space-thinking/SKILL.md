---
name: negative-space-thinking
description: >-
  Applies Negative Space Thinking (defining explicit boundaries, non-goals,
  prohibited actions, exclusions, and invariants) before and during task
  execution. Use when designing AI agent harnesses, tool/MCP schemas, system
  prompts, memory architectures, software specifications, refactoring plans, or
  safety-critical code where preventing scope drift, unintended side effects,
  and tool misuse is essential. Do NOT use for trivial factual lookups, simple
  one-line edits, or open-ended brainstorming where constraints are intentionally
  suspended.
---

# Negative Space Thinking for AI Agents

Negative Space Thinking defines a system, plan, or tool not only by **what it does** (*positive space*), but by **what it must never do, touch, store, or assume** (*negative space*). Most agent failures—scope drift, wrong tool selection, destructive side effects, context bloat, and silent regressions—happen in unguarded negative space.

---

## Core Workflow

Execute these 4 steps whenever planning, writing code, or designing agent components:

### Step 1: Carve Out the Boundary (Pre-Execution)
Before proposing a solution or calling mutating tools, explicitly list:
1. **Out-of-Scope Targets (Blast Radius):** Files, directories, modules, tables, or APIs that MUST NOT be modified.
2. **Behavioral Invariants:** Existing behaviors, public signatures, data formats, or performance bounds that MUST remain unchanged outside the target change region (*patch locality*).
3. **Forbidden Shortcuts:** Anti-patterns that look tempting in the moment (e.g., weakening a test to make it pass, catching all exceptions silently, adding unrequested dependencies, or bypassing type checks with `any` / `unsafe`).
4. **Stop Conditions ( escalation triggers ):** Conditions under which the agent must **halt and ask** rather than guess (ambiguous destructive intent, missing credentials, contradictory requirements, unexpected production state).

### Step 2: Apply Domain-Specific Negative Space Rules

Select the matching playbook below (or read [playbooks.md](./references/playbooks.md) for full templates):

* **Designing Agent Tools / MCP Schemas:**
  * Every tool `description` MUST include a `"Do NOT use when..."` clause naming sibling tools to use instead.
  * Mark parameters `required` ONLY if execution is impossible without them (prevents hallucinated arguments).
  * Scope permissions to the narrowest action (prefer read-only or draft-only tools over arbitrary execution).
* **Writing System Prompts / `AGENTS.md` / Skills:**
  * Pair positive workflows with explicit prohibitions (*what the control plane or agent does NOT own*).
  * Keep always-loaded instruction files lean; push detailed reference material to on-demand files so context is not polluted.
* **Designing Agent Memory & Context:**
  * Define an explicit **Never-Store List** before writing memory logic: never persist secrets/`.env`, raw source trees, ephemeral diffs, full stack traces, build artifacts, or `"did X today"` status noise.
  * Enforce eviction/TTL rules for transient state so yesterday's temporary constraint does not fossilize into a permanent rule.
* **Writing & Refactoring Software (*Negative-Space Software*):**
  * Encode *what the code provably cannot do* using the strongest mechanism available in the language:
    1. **Type system & unrepresentable states** (sum types, non-empty lists, validated newtypes, `readonly`/`const`).
    2. **Pre/post-condition contracts & assertions** (`requires` / `ensures`, runtime schema validation at boundaries).
    3. **Capability & syscall isolation** (pure functions with zero I/O, explicit filesystem/network allowlists, total termination without unbounded loops).
  * Verify **negative test cases**: assert that invalid inputs are rejected, unauthorized paths fail closed, and untouched features suffer zero regression.

### Step 3: Execute Inside the Seam
While executing:
* Treat every urge to *"just fix this adjacent thing too"* or *"just add an automatic retry/fallback"* as potential **drift**. Check it against Step 1's boundary first.
* When a tool or command returns empty or unexpected output, **fail closed** (report the absence) rather than inventing plausible data.

### Step 4: Negative-Space Verification (Pre-Completion Gate)
Before declaring the task complete, verify the negative space using [checklist.md](./references/checklist.md):
1. Run `git diff` / status inspection to confirm **zero unintended file edits**, leftover debug logs, or leaked secrets.
2. Confirm no existing tests, comments, docstrings, or public contracts were silently deleted or weakened.
3. Confirm both positive tests (*it does X*) and negative tests (*it refuses non-X without side effects*) pass.
