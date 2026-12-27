# Negative-Space Pre-Completion Checklist

Run through this gate before finalizing plans, code edits, or agent configurations:

## 1. Scope & Drift Check
- [ ] Did I modify ONLY the files and symbols required for the user's request?
- [ ] Did I resist adding unrequested features, extra retries, silent fallbacks, or new dependencies?
- [ ] Are all existing comments, docstrings, and public interfaces outside the target change preserved intact?

## 2. Failure & Boundary Check
- [ ] What happens when input is empty, `null`, malformed, or at extreme bounds? Does it fail closed with a clear error rather than guessing or corrupting state?
- [ ] Are permissions, file paths, and external calls scoped to the minimum necessary privilege?
- [ ] If designing tools/prompts/skills: does every component clearly state **when NOT to activate or call it**?

## 3. Memory & Artifact Hygiene
- [ ] Are zero secrets, tokens, `.env` values, debug `print`/`console.log` statements, or temporary scratch files left in tracked directories?
- [ ] If updating agent memory or rules: does every added rule prevent a concrete future mistake without duplicating existing context?

## 4. Verification Symmetry
- [ ] **Positive proof:** Have I verified that the solution does what was asked?
- [ ] **Negative proof:** Have I verified that invalid cases are rejected and adjacent behaviors did not regress?
