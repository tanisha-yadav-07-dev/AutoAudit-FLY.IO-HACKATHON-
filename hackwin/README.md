# Hackathon Win

A private, human-gated hackathon research and build workspace. It performs scheduled three-hour discovery, researches official requirements, helps refine an idea, proposes narrowly scoped provider access, generates code, runs isolated Playwright QA, and prepares a submission pack. **It does not auto-register, publish, or submit.** Registration and final submission remain manual.

## Execution architecture and connector choice

**Sprites is the only execution-environment connector product in this design.** We are not adding Cron, a second sandbox provider, a separate SSH product, or Fly private-network connectors just to increase the integration count. The dashboard already controls the Fly app through its server-side API; the actual worker-to-worker path is private Sprite-to-Sprite service access.

- **Orchestrator/dashboard:** the existing hack-win Fly Machine hosts the owner-only control room and shared state. It coordinates approvals and uses a server-side Sprites API token to create a clean Tester fork and invoke the Builder bridge. The token is never sent to the browser or generated project.
- **Builder bridge Sprite:** the existing mcp-flyhack-docker-verify Sprite is reused as a narrow bridge. Bootstrap labels it hw-builder and installs sprite_builder_bridge.py. Its egress policy permits only POST /run to *.sprite.internal; it cannot use public internet egress after bootstrap. This bridge does not yet make the Builder or Security agents independent autonomous agents—the current code-generation and review roles remain in agents.py.
- **Playwright template Sprite:** hw-playwright-template is created directly from mcr.microsoft.com/playwright/python:v1.66.0-noble. The worker code and token file are installed once, the private test-runner service is registered on port 8090, and a checkpoint is taken after the service health check.
- **Service grant:** hw-builder-to-tester allows only the hw-builder label selector to call the test-runner service on hw-tester Sprites. The endpoint is private; it is not given a public URL. The worker also requires a separate 32+ character HMAC bearer token.
- **Checkpoint and fork:** each QA run forks the prepared template checkpoint. The fork inherits its service definition, labels and egress policy, and receives an ephemeral disk. The Builder bridge sends the source archive to that fork through the private service grant.
- **Ephemeral evidence loop:** the Tester runs the app in a temporary workspace as an unprivileged user, executes HTTP/browser checks, captures mobile/tablet/desktop screenshots, returns a bounded evidence archive and code digest, and is deleted after the result is received. The dashboard verifies the code digest and screenshot archive hash before recording QA. Packaging and Gate 3 are blocked if QA is stale, failed, or ephemeral cleanup failed.

The Tester has deny-all outbound network policy. The Builder bridge can make only the private test POST. Generated project code receives no API keys or inherited app secrets. The test browser blocks requests outside the local app. The private service grant and HMAC token are separate controls; neither replaces input validation or process limits.

Dockerfile.tester is the reproducible custom-image definition. The bootstrap currently uses the public Microsoft Playwright image directly, then installs the worker source once and checkpoints it; this avoids maintaining a second image registry package.

### What is not yet complete

The current repo has discovery, research, idea coaching, API requirement validation, a shared SQLite brain, approvals, code generation and LLM review roles. The Sprites integration adds the isolated Tester + Playwright evidence path. **Independent persistent Architect, Backend, Frontend and Security Sprites are not yet implemented.** The current Builder Sprite is a private bridge, not a full builder agent. Actual hackathon registration is not automated; the owner registers manually after Gate 1.

## Agent skills and scheduled discovery

The uploaded skill references are mapped into reviewed, role-specific guidance in `skillbook.py` rather than injecting entire Markdown files into every prompt. This keeps irrelevant framework examples and embedded instructions out of agent context.

- Builder: TDD + security guidance.
- Security, UI/UX and reliability reviewers: security + verification + E2E guidance.
- Discovery and research: evidence verification + security guidance.
- API requirement reviewer: least-privilege security guidance.
- Submission packager: verification + E2E guidance.

All retrieved pages, uploaded documents, skill references and model output remain untrusted data. Deterministic validators and human approval gates remain authoritative.

The server schedules discovery every three hours by default. The interval can be overridden with `HW_DISCOVERY_INTERVAL_SECONDS` (bounded between 15 minutes and 24 hours). A run is skipped until an Anthropic or OpenAI provider is connected; failures are recorded as safe status codes, not raw provider responses. Manual discovery uses the same lock and resets the next scheduled time. Discovery only creates candidate records—it never registers or submits.

## Human approval gates

1. **Registration review:** inspect official rules, age/region/guardian requirements, deadlines and fees. Register yourself on the host website.
2. **Idea approval:** approve the current idea after reviewing the coach output. Changing the idea invalidates the approval hash. API access has its own approval record.
3. **Submission approval:** approve a current package only after QA passes against the exact current code and the required upstream approvals remain valid. You still submit manually on the hackathon website.

## Local development

Python 3.11+ is recommended.

    python -m venv .venv
    . .venv/bin/activate
    pip install -r requirements.txt
    playwright install chromium
    python -m unittest -v

Set local-only secrets in your shell (never commit them):

    export VAULT_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
    export HW_SESSION_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
    export GOOGLE_CLIENT_ID="<Google OAuth web client ID>"
    export GOOGLE_CLIENT_SECRET="<Google OAuth web client secret>"
    export GOOGLE_REDIRECT_URI="https://hack-win.fly.dev/auth/google/callback"
    export HW_GOOGLE_OWNER_EMAIL="<exact Google account email allowed to sign in>"
    export HW_ALLOWED_HOSTS="hack-win.fly.dev"
    export PORT=8080
    export HW_BIND=127.0.0.1
    export VAULT_PATH="$PWD/private/vault.enc"
    export BRAIN_PATH="$PWD/private/brain.db"
    export WORKSPACE="$PWD/workspace"
    mkdir -p private workspace
    python web.py

Open http://127.0.0.1:8080. For local HTTP only, the cookie's Secure attribute means browser login may not persist; use a local HTTPS reverse proxy for a full session test.

## One-time Sprites 2 bootstrap

The app does not receive Sprites credentials from the ChatGPT connector. Create two dedicated Sprites API tokens in Fly.io. Use SPRITES_ADMIN_API_TOKEN only in your secure local shell for the one-time bootstrap; it needs permission to create/configure the template, service, checkpoint, network policies and grant. Use a separate, narrower SPRITES_API_TOKEN in the Fly app at runtime; it needs only read/list, fork, exec and delete permissions for the named Builder/Tester Sprites. Do not paste either token into chat, commit them, or put them in command-line arguments. Prefer label- and operation-scoped tokens where Fly supports them. Revoke the bootstrap token after setup if it is no longer needed.

Generate a separate worker HMAC token locally and keep it in a password manager or secret store:

    export SPRITES_WORKER_SHARED_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
    # Load SPRITES_ADMIN_API_TOKEN from your secure local secret store, then:
    python sprites_admin.py

The bootstrap is intentionally conservative: it refuses to overwrite an existing template image or unexpected network policy. It creates hw-playwright-template from the Microsoft Playwright image, installs the worker, applies the Tester deny-all egress policy, applies the Builder's private-only POST policy, health-checks the service, checkpoints it, labels the existing Builder bridge Sprite, installs the bridge and creates hw-builder-to-tester. Adding the first network policy cold-restarts the affected Sprite; do this only when no job is running. The existing Builder Sprite was inspected and currently has Python 3 installed and no network policy.

The bootstrap prints a checkpoint_id. Configure these server-side values on the Fly app (never in frontend variables):

- SPRITES_API_TOKEN (runtime-scoped token; do not use the admin token here)
- SPRITES_WORKER_SHARED_TOKEN
- SPRITES_TESTER_TEMPLATE=hw-playwright-template
- SPRITES_TESTER_CHECKPOINT=<checkpoint_id printed by bootstrap>
- SPRITES_BUILDER_SPRITE=mcp-flyhack-docker-verify

Use the Fly dashboard's secret manager or a local protected environment file imported with fly secrets import. Do not commit the file. After deployment, use **Check Sprites setup** in the control room. It verifies the image, labels, checkpoint, service, service grant, shared token presence and egress policies without returning credentials.

Sprites are usage-billed. The intended steady state is one durable template plus the existing Builder Sprite, with one ephemeral Tester fork per run; the fork is deleted after evidence is returned. No new Sprite or deployment has been created by this code commit.

## Fly.io deployment and persistence

The correct deployment config for the existing app is the repository-root fly.toml (hack-win, region iad) and root Dockerfile. Do not deploy using the nested hackwin/fly.toml (it points at a different region). The GitHub deployment workflow deploys on pushes to main only when the repository secret FLY_API_TOKEN exists.

The Fly app was inspected before this change: its Machine is stopped, no app secrets were reported, and no persistent volume is attached. A GitHub push alone therefore cannot make the authenticated app operational. Google sign-in remains fail-closed until all OAuth settings are configured. Without a mounted persistent volume, the existing SQLite project state, encrypted provider vault and screenshot evidence are not durable across Machine replacement. A Fly volume is billable and has not been created. Do not treat a successful image deploy as proof that the product is ready.

Required server-side Fly secrets for Google sign-in:
- GOOGLE_CLIENT_ID
- GOOGLE_CLIENT_SECRET
- GOOGLE_REDIRECT_URI=https://hack-win.fly.dev/auth/google/callback
- HW_GOOGLE_OWNER_EMAIL (the one exact Google account permitted)
- HW_SESSION_KEY (at least 32 random characters)
- HW_ALLOWED_HOSTS=hack-win.fly.dev

Existing application secrets also include VAULT_KEY, SPRITES_API_TOKEN and SPRITES_WORKER_SHARED_TOKEN. The app should also have SPRITES_TESTER_TEMPLATE, SPRITES_TESTER_CHECKPOINT and SPRITES_BUILDER_SPRITE configured server-side. Never put any of these values in frontend variables or commit them. VAULT_KEY must be backed up securely; losing it makes the encrypted provider vault unrecoverable.

The Google OAuth web client must register the exact redirect URI above. The application validates Google's ID-token signature, issuer, audience, expiry, issue time, nonce and verified email, then enforces an exact owner-email allowlist. The browser receives only a short-lived, signed, HttpOnly session cookie and a CSRF token. Every private request also checks an active session record in SQLite; logout revokes that record, and a missing database record fails closed. The session expires after 20 minutes; rotating HW_SESSION_KEY invalidates all sessions. Because no Fly volume is attached, SQLite state is still not durable across Machine replacement; a replacement will require a fresh sign-in and may lose project/vault data until persistent storage is configured.

## Security limitations and verification

- The local runner is a basic process boundary, not a hardened container sandbox. It does not block all outbound networking or guarantee protection from kernel vulnerabilities, all resource exhaustion, or every local side channel. The Sprites Tester is the isolated browser-test environment; do not treat the local preview runner as a security boundary.
- LLM prompt instructions are not a security boundary. Model output remains untrusted; deterministic validation is required and code review is still necessary.
- Playwright QA is not a penetration test or a security certification. The Tester validates the submitted code digest and screenshot archive, but browser smoke tests cannot prove the absence of vulnerabilities.
- Google sign-in authenticates the application owner only; it does not grant Fly.io, GitHub, Cloudflare or infrastructure access. Protect those provider accounts separately with MFA and least-privilege tokens.
- The current Fly app has no persistent volume; do not assume the shared brain, vault or screenshot evidence will survive Machine replacement until a volume is attached and verified.
- Do not put personal, school, payment or other sensitive user data into prompts or generated projects.
- This project is an automation aid, not a security certification or guarantee that generated apps are safe.

## Files

- web.py — authenticated owner control room, approval gates, remote QA trigger and evidence download
- sprites_runtime.py — fixed-origin Sprites API client, checkpoint/fork/grant management and remote QA orchestration
- sprites_admin.py — one-time idempotent template, service, network policy and grant bootstrap
- sprite_tester_service.py — private Playwright service, bounded archive extraction, unprivileged app process and screenshots
- sprite_builder_bridge.py — narrow private Builder-to-Tester service caller
- runner.py — local Unix-socket supervisor for optional local preview
- agents.py — discovery, research, idea coaching, requirements and build orchestration
- skillbook.py — reviewed role-specific skill guidance derived from the uploaded TDD, security, verification and E2E skill files
- scheduler.py — persisted three-hour discovery schedule and overlap prevention
- brain.py — SQLite shared state and approvals
- vault.py — encrypted provider key vault
- broker.py — exact-scope local provider gateway
- qa.py, clicker.py — HTTP and browser smoke tests used by the remote Tester
- Dockerfile, Dockerfile.tester, fly.toml, start.sh — dashboard and Tester runtime configuration
