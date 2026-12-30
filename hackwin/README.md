# Hackathon Win

A private, human-gated hackathon research and build workspace. It discovers candidate hackathons, researches official requirements, helps refine an idea, proposes narrowly scoped provider access, generates code, and prepares a submission pack. **It does not auto-register, publish, or submit.** Those actions remain manual.

## Architecture

- **Web control room**: authenticated owner-only UI on Fly HTTPS; password login, short-lived signed `__Host-` session cookie, CSRF token, exact origin allowlist, login throttling, a per-session AI action budget, CSP nonce, and no API secrets returned to the browser.
- **Shared brain**: SQLite database on a persistent Fly volume, WAL mode, serialized thread access, approval hashes, and an audit table.
- **Agents**: LLM calls return untrusted data. Deterministic Python validation filters provider names, methods, paths, file paths, and output sizes.
- **Vault**: Fernet authenticated encryption at rest. Master key comes from the `VAULT_KEY` environment secret. Provider keys are never committed to Git. Supabase accepts only a publishable key or a legacy `anon` JWT, never `service_role`.
- **Provider gateway**: binds only to loopback; exact provider + HTTP method + exact path grants; fixed provider hosts (Supabase project refs are strictly validated); redirects, query strings, path traversal and unapproved methods are rejected; one-hour TTL, request cap and bounded concurrency.
- **Generated code**: launched only after the human approval gates. A narrow root supervisor with no Fly secrets starts `app.py` as `nobody` with a cleared environment, no-new-privileges, CPU/address-space/file/process limits, and only a temporary scoped gateway grant. It opens only the active project's directory to that process; other project directories remain owner-only. The gateway token is never sent to the browser. This is a basic process boundary, **not a hardened container sandbox**: same-kernel isolation and unrestricted outbound networking remain. Use a separate throwaway Fly Machine for genuinely untrusted code.

## Human approval gates

1. **Registration review** — inspect official rules, age/region/guardian requirements, deadlines and fees. Register yourself on the host website.
2. **Idea approval** — approve the current idea after reviewing the coach output. Changing the idea invalidates the approval hash.
3. **Submission approval** — approve a current package only after QA passes against the exact current code. You still submit manually on the hackathon website.

API access has a separate approval record. Agents may propose access, but only the fixed provider catalogue and exact method/path grants are accepted.

## Local development

Python 3.11+ is recommended.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
python -m unittest -v
```

Set local-only secrets in your shell (never commit them):

```bash
export VAULT_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export HW_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export HW_SESSION_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export HW_ALLOWED_HOSTS="127.0.0.1,localhost"
export PORT=8080
export HW_BIND=127.0.0.1
export VAULT_PATH="$PWD/private/vault.enc"
export BRAIN_PATH="$PWD/private/brain.db"
export WORKSPACE="$PWD/workspace"
mkdir -p private workspace
python web.py
```

Open `http://127.0.0.1:8080`. For local HTTP only, the cookie's Secure attribute means browser login may not persist; use a local HTTPS reverse proxy for a full session test. The deployed Fly app uses HTTPS.

Connect an AI provider through the CLI so the key is entered with hidden terminal input:

```bash
python main.py connect anthropic
# or
python main.py connect openai
```

For Anthropic, set `MODEL` to a model enabled on your account. API provider use can incur charges. Keep provider budgets and keys restricted.

## Fly.io deployment

The Fly connector used during preparation can inspect and operate existing resources and Sprites, but it does not expose app creation or image deployment. The project is prepared; **you must create the dedicated Fly app and volume in your own Fly account**. Do not deploy this over another app.

1. Set the app name in `fly.toml` instead of `CHANGE-ME`.
2. Create a dedicated app and persistent volume:

```bash
fly apps create YOUR_APP_NAME
fly volumes create hw_data --size 1 --region bom -a YOUR_APP_NAME
```

3. Generate and set secrets locally. Enter a strong, unique admin password when prompted; it is not written to the repository:

```bash
VAULT_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
HW_SESSION_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
read -rsp "Choose a unique admin password (20+ characters): " HW_ADMIN_PASSWORD; echo
fly secrets set -a YOUR_APP_NAME \
  VAULT_KEY="$VAULT_KEY" \
  HW_ADMIN_PASSWORD="$HW_ADMIN_PASSWORD" \
  HW_SESSION_KEY="$HW_SESSION_KEY" \
  HW_ALLOWED_HOSTS="YOUR_APP_NAME.fly.dev"
unset VAULT_KEY HW_ADMIN_PASSWORD HW_SESSION_KEY
```

4. Deploy:

```bash
fly deploy ./hackwin -c ./hackwin/fly.toml -a YOUR_APP_NAME --ha=false
fly status -a YOUR_APP_NAME
fly logs -a YOUR_APP_NAME
```

5. Open `https://YOUR_APP_NAME.fly.dev` and sign in with the generated admin password. Store it in a password manager. Do not paste secrets into chat, GitHub, issue comments, or screenshots.

To connect an AI provider after deployment, sign in to the HTTPS control room and enter the key in the **Connect provider** field. For Supabase, also enter the exact project URL; only publishable/anon keys are accepted. Keys are encrypted server-side and are never returned to the browser. The master key and provider keys persist encrypted on the volume. Back up the volume securely. Losing `VAULT_KEY` makes the encrypted provider vault unrecoverable. If using OpenAI, also set `LLM=openai` and `MODEL` to a model enabled for your account; for Anthropic, `LLM=anthropic` is optional and `MODEL` should be a model enabled on your account. Set provider spending limits in that provider's dashboard.

## Generated project workflow

After the first and second approvals and API-access approval:

- Click **Build project** in the control room.
- Inspect generated source through a read-only Fly SSH console session under `/data/workspace/ID`; do not run it manually as the app user and do not treat model review as proof of safety.
- Click **Start isolated test run**. The server launches the required `app.py` entry point as `nobody`, with a clean environment and short-lived API grants.
- Click **Run QA** to execute local HTTP and browser checks against port 3000. Stop the test run when finished.
- Click **Prepare submission pack** only after QA passes. Gate 3 binds approval to the current hackathon, idea, API requirements, package and exact code digest. QA is not a penetration test or a security certification.

## Security limitations and verification

- Eleven unit/security tests pass. `ruff check .` passes; Bandit reports no actionable findings (the documented 0.0.0.0 bind is required by Fly); `pip-audit` reports no known vulnerabilities in the pinned Python requirements.
- Chromium browser tests passed for the login/logout flow and dashboard at 375px, 768px and 1440px. The local HTTP security smoke test passed its 100-request probe and exposure checks.
- No external provider calls, real hackathon registration, app submission, Docker image build, or Fly deployment has been run. A separate root-runner integration test is included in CI; it exercises the UID drop, cleared child environment and project-directory isolation. The final Docker image and Fly deployment are still not built or run. The Fly app still needs to be created and configured in the account that owns it.
- The web UI is password-protected, but a single-admin password is not MFA. Use a long unique password, protect Fly account access, and do not share the app URL or credentials. Provider keys can be entered in the authenticated HTTPS UI; the browser never receives the stored key back. A per-session hourly AI action budget and provider-connection limit reduce accidental or abusive spend.
- The gateway has exact path grants but is not a general-purpose secure API proxy. Only use short-lived, low-privilege provider keys.
- The runner is a basic process boundary, not a hardened container sandbox. It does not block all outbound networking or guarantee protection from kernel vulnerabilities, all resource exhaustion, or every local side channel. Use a disposable isolated machine for genuinely untrusted code.
- LLM prompt instructions are not a security boundary. Model output remains untrusted; deterministic validation is required and code review is still necessary.
- Do not put personal, school, payment, or other sensitive user data into prompts or generated projects.
- This project is an automation aid, not a security certification or guarantee that generated apps are safe.

## Files

- `web.py` — authenticated owner control room and isolated test-run supervisor
- `runner.py` — narrow Unix-socket supervisor; it receives no Fly secrets, restricts project-directory visibility, and only launches a fixed `app.py` command as `nobody`
- `main.py` — CLI workflow and approval fallback
- `agents.py` — discovery, research, idea coaching, requirements and build orchestration
- `brain.py` — SQLite shared state and approvals
- `vault.py` — encrypted provider key vault
- `broker.py` — exact-scope local provider gateway
- `qa.py`, `clicker.py` — local HTTP and browser smoke tests
- `Dockerfile`, `fly.toml`, `start.sh` — Fly runtime configuration
