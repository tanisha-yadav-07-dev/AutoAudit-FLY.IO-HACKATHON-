# Hackathon Win — Product and Engineering Contract

## Product promise

One owner enters one AI API key. Six code-defined specialists work under one orchestrator to discover suitable hackathons, develop an approved concept, build it, review security, test responsiveness with Playwright, and prepare a truthful submission package.

The product has one primary interface: the public word-search hero, then the authenticated six-agent workspace. No generic multi-provider integration dashboard.

## User journey

1. **Hero:** interactive word-search challenge with keyboard and pointer selection. It is not an authentication factor.
2. **Bot gate:** visible Cloudflare Turnstile. The server verifies Siteverify, hostname, and action before accepting the shared app password.
3. **Application access:** `FLY_PASSWORD` grants only browser use. Sessions are signed server-side and use Secure, HttpOnly, SameSite cookies.
4. **One model key:** the owner enters one OpenAI, Anthropic, or Gemini API key. Provider is detected from the key format; a server-side model-list check chooses an available text model. The key is encrypted with `VAULT_KEY`, never returned to the browser, and never passed to generated code or the Tester.
5. **Discovery setup:** country, broad age band, student status, participation mode, fee preference, and interests are configurable. Age/student status default to unknown. Scheduled search runs every three hours after model setup.
6. **Idea brief:** Idea Conceiver researches official rules and prior winners, challenges assumptions, and develops a canonical concept. The user supplies the idea and definition of done and approves the concept before build.
7. **Orchestration:** Builder → Security & Engineering Quality → UI & Tests (Playwright) → Submission & Delivery. Every stage emits persisted state and evidence. Bounded remediation only; repeated failures stop.
8. **Delivery:** source files, verified screenshots, test report, security findings, demo plan, and submission text. The user reviews and submits manually.

## Six agents

1. **Discovery:** official event/rules evidence, dates, age/region/student/team restrictions, fees, tracks, judging criteria, deliverables, match rationale, unknowns. No unsupported eligibility claims.
2. **Idea Conceiver:** alternatives, winner research, counterarguments, user journeys, architecture/data-flow diagrams, failure cases, acceptance tests, MVP and definition of done. Owns canonical concept intent.
3. **Builder:** implements only approved scope in a bounded workspace. No external app integrations, OAuth, third-party API SDKs, or outbound service calls in generated products by default. No code execution in the control plane.
4. **Security & Engineering Quality:** deterministic checks plus independent review for secrets, backdoors, execution sinks, injection, permissions, dependencies, reliability, maintainability, and agent/orchestrator controls. Evidence and severity required. Unresolved medium-or-higher findings block packaging.
5. **UI & Tests:** real Playwright runs at 375×812, 768×1024, and 1440×900. Tests overflow, keyboard focus, interactive controls, browser errors, external requests, and screenshots. Missing tester means blocked.
6. **Submission & Delivery:** package only verified artifacts and evidence. Claims must map to source or tests. Human approval remains mandatory.

## Orchestrator

- Persistent SQLite job and event records.
- One active project job per project.
- Explicit states: queued, running, completed, failed, blocked, cancelled, interrupted.
- Fixed agent order and bounded retry budget.
- One repair cycle after security review and one UI repair cycle after Playwright failures.
- Model output cannot add tools, credentials, permissions, or skip approval gates.
- Prompt inputs, repository files, webpages, search results, and skill documents are untrusted data.
- Jobs interrupted by process restart are marked interrupted, not falsely resumed.
- Discovery scheduler checks every 30 seconds and launches a search when the three-hour interval has elapsed and a model key is configured.

## Credentials and API boundaries

The only user-facing credential is one AI model API key. The server supports model API calls only for the configured provider. No Stripe, Supabase, Resend, OAuth, or user-defined service integrations are exposed.

Server-only internal endpoints remain necessary for:
- Cloudflare Turnstile Siteverify.
- The user's selected AI model and its built-in search tool, when used.
- Fly/Sprites control-plane calls to the private, disposable Playwright Tester.

Internal credentials are Fly secrets and are never entered into the browser UI or included in prompts. Generated projects do not inherit them.

## Security and persistence boundaries

- Shared password does not grant Fly, GitHub, or Sprites access.
- Model key is encrypted at rest, never returned or logged.
- Single-owner architecture only; no multi-tenant isolation is claimed.
- Control plane never executes generated project code.
- Tester runs untrusted code in a disposable unprivileged environment with deny-all egress and browser requests restricted to localhost.
- SQLite, vault, workspace, and evidence currently live on Fly Machine storage without a persistent volume. Replacement can lose them; durability is not guaranteed.
- No billable storage or Tester resources may be created without explicit approval.
