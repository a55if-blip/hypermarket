# Prompt dissection

The raw request is intent, not specification. Convert it into a contract that a
stranger could execute, then confirm it in one paragraph.

## Template (fill every field)

```markdown
## Request (verbatim)
<the user's words, unchanged>

## Goal
<one sentence: the outcome, not the activity>

## User and job
<who uses it and what they must accomplish>

## Deliverable
<what exists at the end: app, service, library, fix, document>

## Constraints
- technical: <stack, versions, platforms, data stores>
- operational: <time, budget, environment, command limits>
- policy: <what must not happen>

## Non-goals
<explicitly out of scope this round>

## Acceptance
- [ ] <observable check 1>
- [ ] <observable check 2>

## Evidence required
<commands or artifacts that prove each acceptance item>

## Open questions
- OPEN: <question> -> default if unanswered: <choice + why>

## Decisions
<filled as the work proceeds>
```

## Rules

- Quote the request verbatim first; paraphrase only below it.
- Never invent a requirement the user did not state. Put it under `Non-goals`
  or ask.
- Every acceptance item must be checkable by a command, a test, or a file diff.
- `OPEN` is honest; a guessed default must be written down as a decision.
- If the request contains several applications, split into one contract each.

## Worked example

Request: _"make the live commerce thing deployable and don't lose anything"_

```markdown
## Goal
Ship the live-commerce module as a deployable service with every existing
function preserved or improved.

## Deliverable
Running service + tests + runbook.

## Constraints
- stdlib Python, SQLite, existing repo layout
- no paid API; local models only under a bounded command

## Non-goals
- New payment providers; UI redesign.

## Acceptance
- [ ] ./scripts/verify.sh exits 0
- [ ] SSE endpoint answers with a valid key and 401 without
- [ ] no feature row is "removed" in the feature matrix

## Open questions
- OPEN: deploy target? -> default: container image in the repo (reversible).
```
