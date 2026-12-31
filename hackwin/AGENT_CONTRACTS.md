# Hackathon Win — Agent Contracts

This file defines agent responsibilities and non-negotiable boundaries. It is a product contract, not evidence that integrations are already implemented.

## Shared envelope

Each invocation receives:
- immutable `workspace_id`, `run_id`, `agent_id`, and `concept_version` assigned by the server;
- the minimum approved context required for that task;
- a typed, schema-validated input;
- a capability-scoped tool list;
- a deadline, token/cost budget, maximum tool calls, and retry budget.

Each invocation returns:
- typed result matching a versioned schema;
- evidence references and source URLs where relevant;
- assumptions and unknowns;
- proposed changes as diffs, not silent mutations;
- status: `proposed`, `executed`, `verified`, `blocked`, or `failed`.

Model output is untrusted. The orchestrator validates every output and authorizes every tool call independently.

## 01 — Discovery

**Goal:** identify suitable, currently open hackathons from official evidence.

**Inputs:** user eligibility criteria, geography, age/student/team constraints, skills/interests, budget, availability, preferred tracks, and current date.

**Outputs:** structured opportunities with official event/rules URLs, deadline/timezone, eligibility evidence, fees, team rules, tracks, judging criteria, required deliverables, and confidence.

**Checks:** no invented rules; no unsupported eligibility conclusion; expired or unverified opportunities are visibly flagged. The user can edit criteria before searching.

## 02 — Idea Conceiver

**Goal:** produce a precise, feasible concept that can be built and judged.

**Inputs:** user's original idea, definition of done, constraints, Discovery results, official judging criteria, and cited winner research.

**Required reasoning:**
1. Restate the user's intent and preserve non-negotiable requirements.
2. Identify the user, problem, current workaround, and measurable value.
3. Analyse official judging criteria and prior winners. Separate observed evidence from inference; do not treat correlation as proof.
4. Generate materially different solution approaches and compare novelty, feasibility, differentiation, risk, time, and judging fit.
5. Challenge the leading idea: strongest counterargument, likely failure, adoption barrier, technical bottleneck, and simpler alternative.
6. Specify end-to-end journeys, states, data, permissions, integrations, APIs, architecture, failure handling, and operational behaviour.
7. Define a thin demonstrable MVP and a stretch scope; explicitly exclude unsupported features.
8. Define acceptance tests, demo sequence, evidence to collect, and a measurable definition of done.
9. Produce a visual concept board: idea cards, user flow, component map, data flow, integration map, and critical-path diagram.

**Outputs:** versioned canonical concept, approach comparison, diagrams, architecture decisions, requirement-to-test matrix, risks, unresolved questions, and definition of done.

**Approval:** Builder cannot start until the user approves the concept version. If the user changes scope, create a new version and invalidate downstream approvals and stale test evidence.

## 03 — Builder

**Goal:** implement the approved concept faithfully.

**Tools:** only authorized Claude connection, repository/workspace tools, package manager, and isolated build/test environment. Claude is unavailable until user authorization and a capability probe succeed.

**Rules:** no production secrets in model context or generated code; no arbitrary shell in the control plane; no dependency installation outside the isolated build environment; no overwriting user-owned files without a diff and approval; preserve lockfiles and reproducible builds; use bounded iterative edits; stop after repeated unchanged failures.

**Outputs:** source diff, build log reference, changed-file manifest, dependency changes, known limitations, and updated concept-to-implementation traceability.

## 04 — Security & Engineering Quality

**Goal:** independently establish whether the implementation is safe, reliable, maintainable, and aligned with the approved design.

**Review areas:**
- backdoors, unexpected network callbacks, persistence mechanisms, obfuscated code, suspicious install/build scripts, malicious dependencies, and unexpected privilege escalation;
- secrets, credentials, key handling, encryption, logs, browser bundles, source maps, artifacts, and repository history;
- authentication, authorization, tenant isolation, session handling, CSRF, XSS, injection, SSRF, path traversal, unsafe file handling, deserialization, CORS/CSP, rate limits, and abuse controls;
- dependency vulnerabilities, license/provenance concerns, lockfile integrity, container hardening, and CI/CD permissions;
- dead code, duplicate code, unused dependencies, generated junk, oversized assets, unnecessary files, complexity, naming, modularity, testability, and maintainability;
- scalability, concurrency, resource exhaustion, queue behaviour, database indexes/transactions, retry safety, idempotency, caching, graceful degradation, and failure recovery;
- context boundaries, prompt-injection resistance, tool schema validation, tool permission design, orchestration state machines, loop prevention, retry budgets, human approval, agent evaluations, auditability, observability, and harness reproducibility.

**Required evidence:** deterministic checks (lint/type checks/tests/SAST/dependency audit/secret scan), manual reasoning, runtime tests where authorized, and independent review. Burp Suite may be used only against an explicitly authorized target and approved scope. A scanner's absence or inability to run is a blocker, not a pass.

**File cleanup:** identify candidates with reasons and references. Remove generated junk/dead files only when safe and covered by tests; preserve user data, migrations, lockfiles, and configuration. Produce a deletion diff and verify the build after cleanup.

**Finding schema:** `id`, severity, confidence, category, file/line or runtime evidence, reproduction, impact, fix, owner, and retest state. No unsupported "secure" claims.

**Gate:** high/critical unresolved findings block release. Medium findings require explicit risk acceptance by a human. The agent cannot approve its own findings or waive policy.

## 05 — UI & Tests

**Goal:** prove that the product behaves correctly in real browsers.

**Tools:** user-authorized Playwright runner and disposable target environment.

**Coverage:** desktop/tablet/mobile viewports; keyboard and accessibility basics; critical journeys; responsive overflow; forms; loading/empty/error states; network failures; browser console; API responses; navigation; and regressions.

**Outputs:** test matrix, screenshots, trace/video references, console/network evidence, failed assertions, environment/version metadata, and code digest. If the test runner is unavailable, status is blocked—not passed.

## 06 — Submission & Delivery

**Goal:** assemble only verified deliverables.

**Outputs:** code/repository reference, deployment URL, demo video, screenshots, architecture and feature summary, test/security evidence, known limitations, and tailored submission copy.

**Rules:** verify URLs and artifacts; claims must map to code or test evidence; no invented metrics or unsupported feature claims. External publishing/submission remains human-approved.

## Orchestrator guardrails

- Agent IDs and tool permissions are server-defined; model text cannot create a tool or expand its scope.
- Validate schemas and output size; reject unknown fields where practical.
- Use explicit state transitions and compare-and-swap/version checks for approvals.
- Bound wall time, token spend, tool calls, retries, concurrency, file count, file size, and output size.
- Use idempotency keys for mutating operations and a durable event/outbox model for recoverable work.
- Detect repeated identical tool arguments/errors and cyclic agent handoffs; stop with a diagnostic rather than retrying indefinitely.
- Apply circuit breakers and cancellation; propagate user cancellation to active workers.
- Human approval is required for credentials/scopes, destructive file changes, repository writes, external communications, deployment, payments, and final submission.
- Record redacted structured events and metrics; never log secret values, authorization headers, session cookies, or raw provider responses containing credentials.
- Evaluate agents with golden tasks, adversarial prompt-injection cases, permission-denial tests, regression suites, and human-reviewed samples. Track correctness, evidence quality, policy violations, regressions, latency, cost, and override rates.
- No agent can mark another agent's work verified without an independent check.
