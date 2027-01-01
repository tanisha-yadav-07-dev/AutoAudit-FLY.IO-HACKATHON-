# Hack Win

Hack Win is a private, single-owner hackathon workspace. The public landing page is served at `/`; the authenticated control room is served at `/workspace`.

## Entry and authentication

1. The landing UI loads without exposing workspace APIs.
2. The user completes a Cloudflare Turnstile challenge with action `signup`.
3. The browser posts the one-use token to `POST /auth/google/start`.
4. The server redeems the token with Cloudflare Siteverify and checks `success`, exact action, and exact request hostname. Verification errors fail closed.
5. Only then does the server start Google OpenID Connect with state, nonce, and PKCE.
6. The callback validates Google's ID-token signature, issuer, audience, nonce, verified email, and the configured owner email.
7. A short-lived, signed, HttpOnly, Secure, SameSite session is issued. Its session ID is also stored in SQLite so logout/revocation is enforced server-side.

There is no admin-password route or public setup route. The workspace is only available at `/workspace` after a valid Google session. The configured owner email is the only admitted Google identity.

## Required Fly secrets

The code reads secrets from the server environment. Do not place values in Git, browser storage, logs, or chat.

- `HW_TURNSTILE_SITE_KEY`
- `HW_TURNSTILE_SECRET_KEY`
- `HW_SESSION_KEY` (at least 32 characters)
- `HW_ALLOWED_HOSTS` (must include `hack-win.fly.dev`)
- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI` (exactly `https://hack-win.fly.dev/auth/google/callback`)
- `HW_GOOGLE_OWNER_EMAIL`
- `VAULT_KEY` (used by the encrypted provider-key vault)

The Turnstile site and secret keys, session key, vault key, and allowed-host configuration were present in the inspected Fly app. Google OAuth client credentials and the owner email were not present at inspection time. Until those four Google settings are configured, the landing UI remains available but the Google sign-in button is disabled and the workspace stays locked.

## Runtime and isolation

- The root Docker image runs the full workspace, not only the static landing page.
- The allowlisted skill documents under `skills/` are copied into the image for the Builder, Security & Engineering Quality, and UI & Tests roles.
- The runner starts with a clean environment and does not inherit Fly application secrets.
- The web process runs as the unprivileged `pwuser`; provider credentials remain server-side and are encrypted by the vault.
- Agent actions retain explicit approval gates. Registration and external submission remain manual.
- The public entry point uses a per-response CSP nonce and allows only the Cloudflare Turnstile origin required by the widget. No `unsafe-inline` script policy is added.
- Turnstile verification is bounded by request size, rate-limited before OAuth, and fails closed on upstream errors.

## Persistence warning

The runtime writes SQLite state, encrypted provider keys, and workspace files under `/data`. The inspected Fly app currently has no mounted persistent volume. Without a Fly volume mounted at `/data`, these files can be lost when the machine is replaced or its ephemeral disk is reset. Do not treat this deployment as durable production storage until persistent storage and backup/restore are configured.

## Local checks

From the repository root:

```bash
python -m unittest discover -s hackwin -p 'test_*.py'
ruff check hackwin
bandit -q -r hackwin
```

The production image is built from the root `Dockerfile`; the isolated Playwright tester image is built separately from `hackwin/Dockerfile.tester`.
