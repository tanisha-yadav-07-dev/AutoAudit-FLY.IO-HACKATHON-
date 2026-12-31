# Hackathon Win — Agent Contracts

These are the code-level role contracts loaded from `skills/*.md`. They describe required behaviour; a configured environment and passing execution evidence are still required before an agent is considered operational.

## Shared envelope

Every agent receives a server-assigned project/run/agent identity, a bounded input, a versioned skill, and the minimum necessary context. Model output is untrusted and schema-validated. The orchestrator—not the model—controls state transitions, retries, permissions, and approvals.

No agent may read or emit the model key, Fly secrets, Sprites credentials, session cookies, or raw authorization headers. No generated project receives those values.

## 01 — Discovery

- Scheduled every three hours after model-key setup; manual run is also available.
- Uses configured country, broad age band, student status, participation mode, entry-fee preference, and interests.
- Searches official event and rules pages; returns source URLs, deadlines/timezones, eligibility evidence, team rules, fees, tracks, judging criteria, deliverables, and match rationale.
- Age/student eligibility remains unknown unless official rules establish it.
- Deduplicates by HTTPS event URL and updates prior records.
- No registration, messages, or form submission.

## 02 — Idea Conceiver

- Researches official requirements, host capabilities, judging rubric, and past winners.
- Separates evidence, inference, and unknowns.
- Challenges the user's idea and identifies the weakest assumption and strongest counterargument.
- Produces a versioned concept, user journeys, architecture, data flow, acceptance tests, MVP, and definition of done.
- Builder is blocked until the user approves the current idea.

## 03 — Builder

- Implements only the approved concept and supplied constraints.
- Validates file paths, file count, file size, and secret patterns before atomic writes.
- Generated product code is local/self-contained by default: no external API clients, OAuth, provider SDKs, or API keys.
- Does not execute generated code in the control-plane process.
- Returns source files and a changed-file manifest.

## 04 — Security & Engineering Quality

- Independently reviews generated files; does not trust Builder claims.
- Deterministic checks parse Python, detect secret-like patterns, identify dangerous execution calls, and reject third-party API client patterns.
- Model review checks backdoors, network callbacks, XSS, injection, authn/authz, CSRF, privacy, dependencies, resource exhaustion, concurrency, error handling, maintainability, and agent/orchestrator boundaries.
- Findings include severity, confidence, file, evidence, impact, reproduction, remediation, and retest state.
- Unresolved medium/high/critical findings block packaging. The model review is not a security certification.

## 05 — UI & Tests

- Uses the private Playwright Tester against the exact source digest.
- Tests mobile 375×812, tablet 768×1024, desktop 1440×900.
- Checks horizontal overflow, interactive names and target size, keyboard focus, browser console/page errors, external network attempts, and critical controls.
- Captures screenshots and an integrity-checked evidence archive.
- A missing/unavailable Tester, failed startup, digest mismatch, missing screenshots, or failed assertion is blocked/failed—not passed.

## 06 — Submission & Delivery

- Runs only after security and Playwright gates pass.
- Prepares submission copy, demo plan, architecture summary, source manifest, screenshots, test report, and security findings.
- Only claims features that exist in source and have matching evidence.
- External registration and final submission remain manual.

## Orchestrator guardrails

- Fixed agent allowlist and execution order.
- One active job per project.
- Persistent job/event state; interrupted jobs are marked interrupted.
- Bounded AI budget, tool calls, file count/size, and one repair pass per relevant stage.
- No cyclic agent handoffs or infinite retries.
- Human approvals for registration review, concept, and final submission.
- No external service integrations in generated product scope by default.
- Internal Cloudflare, AI-provider, and Fly/Sprites endpoints remain server-side infrastructure operations.
