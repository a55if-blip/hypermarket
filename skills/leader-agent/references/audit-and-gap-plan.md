# Audit and gap plan

## Audit checklist

**Shape**
- [ ] Entry points, modules, data stores, external dependencies, generated code
- [ ] Build files and the real toolchain (package manager, lockfiles)
- [ ] Configuration and secrets surfaces (never print secret values)

**Health**
- [ ] Build passes; test suite passes; lint/type check pass - record exact counts
- [ ] Coverage gaps: modules with no tests
- [ ] Flaky, skipped or quarantined tests
- [ ] Dead code and duplicated logic

**Correctness and safety**
- [ ] Money, auth, permissions, transactions, migrations
- [ ] Input validation and error handling on every boundary
- [ ] Data loss risks: destructive migrations, non-atomic writes, missing backups
- [ ] Untrusted input paths (files, URLs, model output)

**Product**
- [ ] Every user-visible function and where it lives
- [ ] Broken or half-finished features
- [ ] Accessibility and worst-case content (empty, huge, unbreakable, non-Latin)

## Severity

| Level | Meaning | Examples |
|---|---|---|
| S1 | data loss, security, cannot run | broken migration, leaked key, crash on start |
| S2 | function broken or missing | endpoint wrong, feature absent |
| S3 | deployability | no Dockerfile, undocumented setup |
| S4 | polish | inconsistent spacing, slow query |

## Findings register

```
[S2] escrow_store.rs:180 - unlisted price coerced to 0 - evidence: test_x fails
```

One line per finding: severity, `file:line`, symptom, evidence. No evidence, no
finding.

## Plan template

```markdown
# Plan - <goal>
Baseline: <command> -> <result>
| # | Slice | Findings | Check that must pass | Risk |
|---|-------|----------|----------------------|------|
| 1 | ...   | S1        | `cargo test -p admin-backend` | low |
```

Rules: one slice = one verifiable outcome; S1 first; no slice depends on an
unverified one; every slice names the command that proves it.

## Feature matrix (no-function-lost gate)

```markdown
| Feature | State | Evidence |
|---------|-------|----------|
| create escrow obligation | rebuilt | tests/escrow_api.rs |
| dispute -> refund | added | tests/escrow_state.rs |
| seller catalog SSE | kept | tests/test_sse_server.py |
```

Allowed states: `kept`, `enhanced`, `rebuilt`, `added`. A `removed` row stops
the work until the user decides.
