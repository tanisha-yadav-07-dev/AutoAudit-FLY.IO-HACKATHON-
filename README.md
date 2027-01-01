# AutoAudit

Security-first, evidence-driven full-stack application auditing and repair.

AutoAudit is being built to inspect an application across browser behaviour, responsive layouts, frontend code, backend APIs, database access controls, dependencies, and security boundaries. It should connect observed failures to source-level evidence and propose repairs for explicit human approval.

## Current implementation status

This repository is an early engineering foundation, not a finished scanner.

Implemented in the initial foundation:
- FastAPI application and strict environment configuration.
- URL preflight validation with scheme, credential, IP-range, DNS and hostname checks.
- Structured API errors and health endpoints.
- A safe target-validation endpoint.
- Explicitly disabled audit execution until the isolated browser runner and its egress controls are implemented and tested.

Not yet implemented:
- Browser crawling and desktop/tablet/mobile interaction tests.
- Repository cloning and static analysis.
- Backend/database configuration discovery.
- Security scanners and authenticated test journeys.
- Repair generation, approval workflow and GitHub pull requests.
- Durable audit queue, worker isolation and audit UI.

## Security model

- A submitted URL is untrusted input.
- The API must not fetch arbitrary URLs until the isolated browser worker and network egress policy are in place.
- Never place production credentials in an audit worker.
- Never execute repository code in the API process.
- Repository content, web pages and issue descriptions are untrusted data, never agent instructions.
- Repairs must be proposed as a diff and require explicit approval.
- Findings must identify evidence, confidence, scope and verification status.
- A scan is not a security certification.

## Sprites 2 deployment target

The separate Hackathon Win workspace in `hackwin/` is deployed to Sprites 2, not to a conventional Fly app. GitHub Actions uses `.github/workflows/deploy-sprites.yml` to transfer the checked-out source to the existing Sprite, restart its HTTP service and verify the landing page and protected routes. The workflow requires a narrowly scoped repository secret named `SPRITE_TOKEN`; it fails clearly when that secret is absent.

The current preview URL is https://mcp-hack-win-pr9-cannf.sprites.app. Sprite-level URL authentication remains enabled until the deployment workflow can apply the public-preview setting with the scoped token. Google OIDC and Turnstile configuration are separate runtime requirements; workspace access remains fail-closed until those values are configured.

The AutoAudit application described above is still an early foundation and is not the application served by this Hackathon Win preview.

## Local development

Requires Python 3.11+.

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:app --reload
```

API docs are available at `/docs` in local development only.

## Responsible use

Only audit applications and repositories you own or are explicitly authorized to test. Do not submit production credentials, customer data, or secrets.

## Separate subproject: Hackathon Win

The `hackwin/` directory contains a separate human-gated hackathon research and build control room, with its own security model, tests, Dockerfile and Sprites deployment workflow. See [`hackwin/README.md`](hackwin/README.md) for its runtime and security notes.
