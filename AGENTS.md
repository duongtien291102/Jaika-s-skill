# AGENTS.md — Carbon + Hydrogen Token-Saving Harness

Rules for every coding agent operating in this repository:

## 1. Dual-Model Role Separation
- **Gemini Carbon (`carbon-architect`, `gemini-4-carbon`, `high`)**: ONLY for upfront architecture, locking `allowed_paths`, writing invariants/specs, and escalated repair after Hydrogen fails verification **twice**.
- **Gemini Hydrogen (`hydrogen-coder`, `gemini-4-hydrogen`, `medium`)**: Performs 85–90% of work — implementation edits, surgical patches (`replace_in_file`), unit tests, and quick local retries.

## 2. 0-Token Deterministic Gates
- Offload safety, secret scanning, AST syntax checks, and unit tests to `python -m ns_harness verify --compact` (0 LLM tokens).
- Never modify `.agents/negative-space.json` or `.agents/hooks.json` without explicit user confirmation.
- Never read or write `.env`, secrets, or paths outside the active workspace/scope.

## 3. Context & Token Discipline
- Read file slices (≤200 lines) rather than entire large files.
- Prefer surgical `replace_in_file` edits over rewriting entire files.
- Pass only compact diffs and failing check summaries when escalating back to Carbon.
