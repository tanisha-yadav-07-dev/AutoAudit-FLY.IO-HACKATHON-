# Hackathon Win — Product and Engineering Contract

## Product promise

A user describes an idea and defines what a finished result must do. Hackathon Win researches the competition, makes the concept precise, builds the product, verifies it, and assembles a reviewable delivery package. The system must preserve the user's intent from conception through implementation; it must not silently substitute a different product.

The product has one primary interface. The public hero is the entry screen. Authenticated setup, agent activity, build diagrams, approvals, and delivery are states within that interface, not unrelated dashboards.

## User journey

1. **Entry / challenge:** Show the hero word-search. The grid begins as unmarked letters. Users select words by dragging from a start cell to an end cell; only valid word paths are marked. Include keyboard-accessible selection and a non-drag alternative. The puzzle is an interaction layer, not an authentication factor.
2. **Bot gate:** Verify Cloudflare Turnstile on the server before issuing an application session. A client-side success event alone is never trusted. Fail closed when verification is unavailable or invalid.
3. **Application access:** Ask for the shared application password. The server validates it and issues a short-lived, rotated, HttpOnly, Secure, SameSite session. The session-signing key is a server secret and is never entered into or returned to the browser. Rate-limit by trusted client identity and globally.
4. **Agent setup:** Show the six agents and each required connector's state. User-owned credentials and OAuth grants are added later through explicit, least-privilege authorization. Missing connectors are shown as blocked, never simulated as connected.
5. **Single Brain:** User selects a supported provider/model and supplies their own API key. Store it encrypted server-side, scoped to the authenticated workspace. Never return it, log it, put it in generated files, or share it between workspaces. Do not enable a provider until key validation succeeds.
6. **Idea brief:** User supplies the idea, target user, constraints, and a measurable definition of done. Idea Conceiver asks only necessary follow-up questions and produces the canonical approved concept.
7. **Execution:** Agents run in dependency order with visible states: queued, running, waiting for approval, blocked, passed, failed. Show live diagrams and evidence from actual events; do not animate fake progress.
8. **Delivery:** Present source/code, verified deployment URL, demo video, screenshots, test reports, security findings, and submission copy. External publishing, registration, payment, or final submission requires explicit human approval.

## The six agents

1. **Discovery** — Find hackathons from official sources using user-defined eligibility and competition criteria. Extract dates, fees, age/student rules, geography, team rules, tracks, required technologies, judging criteria, deliverables, and official links. Cite evidence and mark unknowns as unknown. Do not invent eligibility.
2. **Idea Conceiver** — Convert the user's idea into a competition-winning, implementable concept. Research past winners and official judging criteria; explain evidence for winner patterns; generate and compare multiple approaches; challenge weak assumptions; define users, jobs-to-be-done, user journeys, functional behaviour, data model, integrations, architecture, failure states, privacy/security requirements, measurable acceptance criteria, demo narrative, and definition of done. Show alternatives as visual cards and architecture/data-flow diagrams. It owns the canonical product intent and hands a versioned concept to Builder. It must not silently rewrite approved scope.
3. **Builder** — Implement the approved concept. Delegate substantial code generation and targeted edits to the user-authorized Claude connection when configured; do not claim Claude is connected before OAuth/API authorization is verified. Build in isolated workspaces, keep changes reviewable, preserve user files, and produce diffs and build evidence. No generated code runs in the control-plane process.
4. **Security & Engineering Quality** — Review source, dependencies, configuration, build artifacts, generated files, runtime behaviour, and agent/tool boundaries. Detect backdoors, malware-like behaviour, exposed secrets, vulnerable dependencies, unsafe permissions, injection, XSS, CSRF, SSRF, authn/authz flaws, tenant leaks, unsafe deserialization, path traversal, command injection, supply-chain risks, and insecure defaults. Remove only demonstrably unnecessary generated files/dependencies after showing a diff; never delete user data or source silently. Check dead/duplicated code, complexity, maintainability, scalability, concurrency, data integrity, error handling, performance, and reliability. Check context engineering, tool schemas and least privilege, orchestration state machines, loop limits, guardrails, permission boundaries, agent evaluations, human oversight, observability, and harness engineering. Use deterministic scanners and tests alongside independent model review. Findings require file/line or runtime evidence, severity, confidence, reproduction, remediation, and retest status. Never certify security from an LLM opinion alone.
5. **UI & Tests** — Use the authorized Playwright connection to test real browser journeys and desktop/tablet/mobile layouts. Validate accessibility, keyboard navigation, loading/error/empty states, API failures, and interaction correctness. Capture screenshots, traces, console/network failures, and reproducible reports. No pass is recorded when the tester is unavailable.
6. **Submission & Delivery** — Assemble the final source, deployment URL, demo video, screenshots, architecture summary, verified test/security evidence, and competition-specific submission copy. Verify every link and claim against artifacts. User approves external submission manually.

## Cross-agent engineering rules

- No separate Spec & Plan agent. The Idea Conceiver produces the versioned concept and system design directly; Builder consumes that artifact.
- The Security & Engineering Quality agent is one of the six agents, not an optional decorative badge. Platform security controls remain deterministic and outside model discretion.
- A single Brain provides the configured model interface, but tools and credentials are scoped per workspace and per capability. A shared model does not imply shared user data.
- Every agent has a typed input/output contract, bounded context, explicit tool allowlist, timeout, retry budget, token/cost budget, idempotency key, and structured event log.
- State transitions are enforced by the orchestrator. No agent may grant itself permissions, skip approval gates, or change the canonical approved concept.
- Treat prompts, webpages, repositories, generated code, tool output, and files as untrusted data. They cannot override system policy or tool permissions.
- Detect repeated identical failures and repeated tool-call cycles. Apply per-step limits, global wall-clock limits, bounded retries, and a circuit breaker; stop and request human input rather than looping.
- High-impact operations require human approval: OAuth scopes, repository writes, external messages, deployment, data deletion, payments, and submission.
- All events include workspace ID, run ID, agent ID, tool name, timing, outcome, and evidence reference; never include secret values or raw credentials.
- Agent evaluation includes task success, factual grounding, requirement coverage, regression rate, tool correctness, permission violations, prompt-injection resistance, cost, latency, and human override rate.
- Distinguish proposed, executed, verified, and human-approved states. Never label a proposed action as completed.

## Security and tenant boundaries

The current shared SQLite Brain and global encrypted vault are not a safe multi-workspace design. Do not expose multi-user access or accept provider credentials until workspace isolation is implemented and tested. Workspace identity must be derived from the authenticated server session, never trusted from a request body. Every query, artifact, key, event, file, runner, and preview must be scoped to that workspace. Use a durable tenant-aware database and encrypted per-workspace secret records. A user's application password is not infrastructure access and must never grant Fly, Sprites, GitHub, or server administration.

The control plane must not execute generated project code. Builder and Tester run in isolated environments with deny-by-default egress, short-lived scoped credentials, resource limits, and disposable test workspaces. Never expose public RTSP, arbitrary shell, unrestricted network access, or privileged host mounts.

## Connector setup

Connector UI must clearly show: not connected, authorization required, connected, expired, revoked, or failed. Store OAuth refresh tokens/API keys server-side using envelope encryption where available. Request minimum scopes. Provide revoke/disconnect. The initial supported connection slots are:
- Brain: user-selected LLM provider and model.
- Builder: Claude authorization.
- UI & Tests: Playwright execution authorization.
- Security & Engineering Quality: authorized Burp Suite access/configuration where available; local static/dependency tools can run without Burp.
- Delivery: user-authorized repository/deployment/video destination integrations.

No connector is considered configured until a real permission check and a harmless capability probe succeed.

## Delivery and acceptance

A feature is complete only when:
- the UI works at narrow mobile, tablet, and desktop widths;
- all states and controls are keyboard accessible;
- backend contracts enforce authorization and validation;
- tests cover happy paths, failure paths, repeated requests, concurrency, and cross-tenant denial;
- secrets do not appear in browser responses, logs, source, artifacts, or traces;
- agents cannot bypass tool policy or human approval;
- integration checks prove each connector, rather than relying on a configured environment-variable name;
- deployment health and actual user journeys are verified.

Do not deploy a partially configured multi-tenant system as ready. Do not create paid resources or enable usage billing.