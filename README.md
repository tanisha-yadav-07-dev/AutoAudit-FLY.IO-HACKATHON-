# Hackathon Win

**Turn a hackathon opportunity into a tested, evidence-backed submission — without handing control to an autonomous agent.**

Hackathon Win is a human-directed workspace for researching competitions, shaping a project idea, planning the APIs a build needs, coordinating specialist agents, and preparing a submission package. Agents do the research and preparation; the owner makes the consequential decisions.

> **Project status:** active development. This repository contains the Hackathon Win application, its runtime and test components, and a GitHub Actions workflow for deployment to Sprites 2. A successful deployment, working external integrations, and a production-ready isolated runner must be verified independently; configuration or workflow code alone is not proof that those services are live.

## What it is designed to do

- **Discover opportunities** — collect hackathon details and keep project information in one workspace.
- **Challenge the idea** — use an idea-coach workflow to refine the problem, approach, and demo.
- **Review integration needs** — identify the minimum provider/API access a project requires before connecting credentials.
- **Build with specialist roles** — use supplied agent skills for building, security and engineering quality, and UI/testing tasks.
- **Test with evidence** — prepare isolated browser checks and retain test outcomes and screenshots where the tester runtime is configured.
- **Prepare the submission** — organize the project summary, evidence, and final materials for human review.

## Human approval is a core control

The workflow has three explicit approval gates:

| Gate | What the owner reviews | What the agent cannot do |
| --- | --- | --- |
| **1 · Registration** | Official rules, eligibility, and registration details | Register for the owner |
| **2 · Idea** | The current idea and its critique | Approve its own idea |
| **3 · Submission** | The final package and evidence | Publish or submit on the owner's behalf |

Agent output is a proposal, not authorization. External registration and submission remain manual owner actions.

## Security model

- **Turnstile before Google sign-in.** The server verifies the one-use token with Cloudflare Siteverify and checks the expected action and request hostname before starting OAuth.
- **Google OpenID Connect.** The callback validates the ID-token signature, issuer, audience, nonce, verified email, and configured owner identity.
- **Private workspace.** The landing page is separate from authenticated workspace routes. There is no public admin-password or setup route.
- **Server-side secrets.** Provider credentials are not returned to the browser. The provider vault encrypts stored keys; the UI displays connection status rather than secret values.
- **Session revocation.** Sessions use secure, HTTP-only cookies and server-side session records so logout/revocation is enforceable.
- **Human-gated external actions.** Agents cannot independently register, publish, or submit.
- **Untrusted-input boundaries.** Hackathon pages, repository content, and agent-provided text must be treated as data, not trusted instructions.

These are implementation controls in the code, not a blanket security certification. Review the current code, runtime configuration, dependency state, and deployment before using real credentials or sensitive project data.

## Architecture at a glance

~~~text
Browser
  |
  | public landing page
  v
Hackathon Win web application
  |
  +--> Turnstile verification --> Google OIDC
  |
  +--> authenticated owner session
  |      |
  |      +--> project state / SQLite
  |      +--> agent and skill orchestration
  |      +--> encrypted provider-key vault
  |      +--> approval-gated actions
  |
  +--> isolated tester service (when configured)
         |
         +--> browser checks, screenshots, test evidence
~~~

The main application lives in the hackwin/ directory. The root Dockerfile defines the production container; hackwin/Dockerfile.tester defines the separate browser-tester image. Agent skill instructions are maintained under hackwin/skills/.

## Deployment: Sprites 2

The intended hosting target for Hackathon Win is **Sprites 2**, not a conventional Fly App deployment.

The GitHub Actions workflow is [.github/workflows/deploy-sprites.yml](.github/workflows/deploy-sprites.yml). It is designed to:

1. Check that the repository Actions secret SPRITE_TOKEN is present.
2. Package repository source while excluding local .env files and Git metadata.
3. Transfer the source to the configured Sprite and run Python syntax validation.
4. Start the HTTP service and configure public access for the landing page.
5. Check the landing page and verify that protected routes do not become public.

The workflow's existence does **not** establish that the target Sprite is currently reachable or that the latest deployment succeeded. Check the [GitHub Actions runs](../../actions) for the actual result before relying on a preview URL.

### Deployment secret

Add a narrowly scoped Sprite token as a GitHub Actions repository secret named:

~~~text
SPRITE_TOKEN
~~~

Create and manage the token from an authenticated Fly CLI session. Do not commit it, paste it into issues or chat, or expose it to browser code. The workflow disables shell tracing and masks the token before CLI use; application-level log redaction must still be reviewed separately.

### Runtime configuration

The Sprite service needs owner-managed runtime configuration for:

- Cloudflare Turnstile site and secret keys
- Google OAuth client ID and client secret
- The exact Google OAuth callback URL
- The single allowed owner email
- An application session-signing key
- The vault encryption key
- An explicit allowed-host list

Use the variable names documented in [hackwin/README.md](hackwin/README.md). Configure values in the Sprite's secret/environment settings, never in Git. Authentication must remain fail-closed while required values are missing.

## Local development

Requires Python 3.11 or newer.

~~~bash
git clone https://github.com/tanisha-yadav-07-dev/Flyhack.git
cd Flyhack

python -m venv .venv

# Windows PowerShell
.venv\\Scripts\\Activate.ps1

# macOS / Linux
source .venv/bin/activate

python -m pip install -r hackwin/requirements.txt
~~~

Set the required environment variables using a local, untracked environment file or your shell. Never use production credentials for local testing. Start the application from the hackwin/ directory:

~~~bash
cd hackwin
python web.py
~~~

The application listens on port 8080 by default. Authentication and protected workspace functionality will not be available until the required OAuth, Turnstile, host, session, and vault configuration is valid.

## Checks

Run the Python test suite from the repository root:

~~~bash
python -m unittest discover -s hackwin -p 'test_*.py'
~~~

Optional static checks, when installed:

~~~bash
ruff check hackwin
bandit -q -r hackwin
~~~

A passing syntax check is not equivalent to a passing test suite, a secure deployment, or a validated isolation boundary. Record the exact checks and environment used when reporting results.

## Repository map

| Path | Purpose |
| --- | --- |
| hackwin/web.py | Authenticated application and API routes |
| hackwin/public.py | Public landing page |
| hackwin/agents.py and supporting modules | Agent workflow and orchestration |
| hackwin/skills/ | Specialist agent instructions |
| hackwin/google_auth.py | Google OIDC and session handling |
| hackwin/turnstile.py | Cloudflare Turnstile verification |
| hackwin/vault.py | Encrypted provider-key storage |
| hackwin/Dockerfile.tester | Separate browser tester image |
| Dockerfile | Main application container |
| .github/workflows/deploy-sprites.yml | GitHub Actions deployment workflow |

## Responsible use

Use the workspace only for hackathons you are eligible to enter. Respect competition rules, intellectual-property requirements, API terms, and rate limits. Review generated code and claims before presenting them. Keep private keys, OAuth secrets, customer data, and production credentials out of prompts, commits, screenshots, and logs.

---

Built for deliberate work: **research carefully, build with evidence, and keep the final decision human.**
