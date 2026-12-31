# Hackathon Win

A private, owner-only hackathon discovery and build workspace. The product has one AI-key setup field and six code-defined agents coordinated by a background orchestrator.

## Entry and access

1. The public hero contains an interactive word-search. It is a UI interaction, not an authentication control.
2. Cloudflare Turnstile is rendered before the application password field is enabled. The server verifies the token with Cloudflare Siteverify and checks the expected hostname and action.
3. The shared `FLY_PASSWORD` grants browser application access only. It does not grant Fly.io, GitHub, Sprites, shell, or infrastructure access.
4. After sign-in, the owner enters one AI API key. The app identifies OpenAI, Anthropic, or Gemini from the key format, calls the provider's model-list endpoint, selects a supported model, and stores the key encrypted with the server-side `VAULT_KEY`. The key is never returned to the browser, written to generated code, inherited by the Tester, or logged.

The product does not offer Stripe, Supabase, Resend, OAuth, arbitrary provider connections, or project API permission grants. Generated products are constrained to local/self-contained functionality and third-party API client patterns are rejected. Internal calls required for Cloudflare verification, the selected AI model, and the private Playwright infrastructure remain server-side.

Model API usage and any provider web-search charges are billed by the selected AI provider. The application cannot guarantee free model usage or free web-search grounding.

## Six agents and skills

Agent behaviour is versioned under `skills/*.md`. Each agent loads its role-specific skill and uses the shared model key through `llm.py`.

1. **Discovery** — Searches hackathons, extracts official rules, deadlines, fee, tracks, team restrictions, deliverables, and judging criteria. Age/student status default to unknown. The owner can set country, broad age band, student status, participation mode, free-entry preference, and interests. Discovery runs every three hours after the model key is configured, deduplicates by event URL, and records source links and eligibility evidence. A model-cited link is not proof of official eligibility; owner verification remains required.
2. **Idea Conceiver** — Researches the host and prior winners, challenges assumptions, and helps create the concept. The user must approve the current idea before Builder starts.
3. **Builder** — Generates the approved self-contained project in the project workspace. It does not receive model or infrastructure secrets and does not execute generated code in the control-plane process.
4. **Security & Engineering Quality** — Runs deterministic source checks and an independent model review. Secret-like values, dangerous execution patterns, syntax errors, and external API client patterns are checked. Unresolved medium/high/critical findings block packaging.
5. **UI & Tests** — Runs the private Playwright Tester against the exact source digest at mobile (375×812), tablet (768×1024), and desktop (1440×900). It checks overflow, interactive controls, keyboard focus, browser errors, and external network attempts; screenshots and test evidence are retained with the report. If the Tester is unavailable, status is blocked, not passed.
6. **Submission & Delivery** — Prepares truthful submission copy and a demo plan only after security and Playwright checks pass. The user approves and submits manually.

## Orchestration

The background orchestrator records durable job states and per-agent events in SQLite. The project pipeline is:

`Idea approval → Builder → Security review → bounded remediation → Security retest → UI test plan → Playwright → one bounded UI repair → Playwright retest → Submission package`

There is no infinite repair loop. Jobs are serialized per project. Interrupted jobs are marked interrupted after a server restart; they are not silently resumed. Discovery has a three-hour scheduler. The UI polls persisted events and displays actual states rather than simulated progress.

## Server-side configuration

Required Fly secrets for the access gate and encrypted model-key vault:

- `FLY_PASSWORD` — at least 24 characters; application access only.
- `HW_SESSION_KEY` — at least 32 characters; session signing.
- `HW_ALLOWED_HOSTS=hack-win.fly.dev`
- `HW_TURNSTILE_SITE_KEY`
- `HW_TURNSTILE_SECRET_KEY`
- `VAULT_KEY` — valid Fernet key; encrypts the one user-supplied model key.

The private Playwright infrastructure additionally requires server-side Fly/Sprites configuration:

- `SPRITES_API_TOKEN`
- `SPRITES_WORKER_SHARED_TOKEN`
- `SPRITES_TESTER_TEMPLATE`
- `SPRITES_TESTER_CHECKPOINT`
- `SPRITES_BUILDER_SPRITE`

These are infrastructure credentials, not user-facing API setup fields. Do not paste them into chat, commit them, or expose them to the browser. Do not create or activate billable Sprites resources without explicit approval.

## Persistence and deployment limits

The app stores its SQLite brain, encrypted key vault, generated project files, and evidence under `/data`. The Fly app currently has no attached persistent volume. These files may be lost when the Machine is replaced or storage is reset. A successful deploy does not establish durable storage. No billable volume has been created.

The root `Dockerfile` and root `fly.toml` target the existing `hack-win` app. The nested `hackwin/fly.toml` is not the production deploy config. GitHub Actions deploys from `main` only when the repository's Fly deploy credential is configured.

## Local checks

Python 3.11+:

```sh
cd hackwin
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest -v
ruff check .
bandit -q -r . -x ./test_security.py
pip-audit -r requirements.txt
```

The remote Playwright Tester is defined by `Dockerfile.tester` and `sprite_tester_service.py`. It runs generated code in a disposable Tester environment as an unprivileged user, blocks external browser network requests, and returns a bounded screenshot/evidence archive. The app refuses to record a QA pass when this infrastructure is not configured.

## Security limitations

- Turnstile is bot friction, not authentication or authorization.
- A shared application password is not MFA or per-user identity.
- The model is not a security boundary. Prompts, webpages, code, and skill content are untrusted inputs.
- The model-based reviewer is not a security certification. Deterministic checks, tests, and human review remain necessary.
- Playwright responsiveness checks are not a penetration test.
- The current app is single-owner. It is not a multi-tenant product.
- No deployment, registration, payment, external communication, or final hackathon submission is performed automatically.
