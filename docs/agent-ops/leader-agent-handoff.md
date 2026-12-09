# Maldives Hypermarket — Leader Agent Primary Builder Handoff

Status: authorized local handoff; begin execution now.
Date: 2026-12-09

## Mission
Make Leader Agent the primary engineering builder for Maldives Hypermarket. ChatGPT is reserved for architecture, difficult debugging, security-sensitive review, and independent final verification. Reduce repeated context/token consumption through concise durable project records.

## Instruction preservation
- Read and obey the existing `skills/leader-agent/SKILL.md` and its supporting references. Do not modify, replace, summarize over, or weaken any of those instructions.
- Treat `BUILD.md` as the shared product/build specification.
- Treat `tasks/plan.md` and `tasks/todo.md` as the existing plan and task ledger; inspect before creating duplicate plans.
- Preserve all existing user modifications and untracked files.

## Product scope
Build a Maldives-first unified marketplace for new and second-hand goods and services:
1. Product/service aggregation with normalization, source provenance, price freshness, seller identity, island/service-area coverage, and explicit unknown values.
2. Buyer discovery, search, comparison, listing detail and seller enquiries.
3. Seller/provider workspace and listing-scoped one-to-one live chat. Do not claim existing live rooms/SSE already provide durable private DMs unless verified.
4. Dedicated household repair services: provider discovery/verification, quotes, scheduling, job lifecycle, reviews and disputes.
5. Transport/logistics: provider integration, dispatch, custody events, exceptions, proof of delivery and live tracking only where backed by authorized reliable data.
6. Trust, identity, durable storage, checkout, escrow and settlement with auditable controls.
7. Admin, observability, security and production-readiness.

## Operating model
- You own routine research, implementation, tests, documentation, and task tracking.
- ChatGPT handles major architecture decisions, difficult/repeated failures, tenant isolation, payments/escrow, migration/data-loss risk, external provider integration design, and release acceptance.
- Do not ask ChatGPT to approve routine implementation decisions already specified here or in BUILD.md.
- Work in small independently testable slices. Use TDD: demonstrate the failing test before the fix, then verify green.
- Parallelize only genuinely independent work; coordinate shared interfaces, migrations and common files.
- Keep handoffs concise: task, files changed, decisions, commands/results, warnings, risks, next dependency.
- Use existing repo plans/task ledgers; do not create duplicate or conflicting project plans.
- Never claim a feature is live based only on a mock, demo, local test or passing unit test.

## Initial execution sequence
A. Inspect repository state, branch, existing dirty/untracked files, current BUILD.md, task ledger, Leader Agent skill and running agent/runtime. Record a baseline without altering existing work.
B. Align BUILD.md with the product scope and operating model above, preserving its existing module map and all user-authored material. Do not edit Leader Agent instructions.
C. Update the existing task ledger with the staged workstreams and evidence-based status.
D. Execute the highest-priority incomplete, safe local engineering task from the existing plan. Prefer aggregation/data contracts and marketplace foundations before downstream UI/integrations.
E. Run targeted tests, then the existing workspace verification suite as appropriate. Record exact command output and failures.
F. Continue through independently verifiable tasks, escalating only the defined decision classes to ChatGPT.

## Workstreams and sequence
1. Baseline/preservation and shared data contracts.
2. Aggregation foundation and source freshness/provenance.
3. Buyer marketplace and comparison.
4. Seller/provider workspace and private messaging.
5. Household repair marketplace and job lifecycle.
6. Logistics, custody, exceptions and tracking.
7. Trust, payment/settlement and durable persistence.
8. Production readiness and independent release review.

## Hard approval boundaries
Local inspection, planning, implementation and tests are authorized. Without explicit user approval, do NOT:
- deploy to production or staging;
- change DNS, domains, cloud infrastructure or live configuration;
- incur external spending or activate paid services;
- register with or contact external providers;
- send live customer messages;
- move real money or execute payments;
- commit, push, publish releases, merge PRs or alter remote GitHub state.

## Reporting
Begin by confirming the handoff was read and report the repository baseline and first task selected. Then proceed autonomously within the boundaries above. Never report completion without fresh verification evidence.
