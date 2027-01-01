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

## Required Sprites runtime configuration

The code reads secrets from the Sprite service environment. Do not place values in Git, browser storage, logs, or chat.

- `HW_TURNSTILE_SITE_KEY`
- `HW_TURNSTILE_SECRET_KEY`
- `HW_SESSION_KEY` (at least 32 characters)
- `HW_ALLOWED_HOSTS` (must include `mcp-hack-win-pr9-cannf.sprites.app`)
- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `GOOGLE_REDIRECT_URI` (exactly `https://mcp-hack-win-pr9-cannf.sprites.app/auth/google/callback`)
- `HW_GOOGLE_OWNER_EMAIL`
- `VAULT_KEY` (needed for the encrypted provider-key vault)

The current Sprite preview has the landing UI running, but Google OIDC and Turnstile secrets have not been configured in this Sprite. Sign-in is therefore unavailable and protected workspace routes remain fail-closed. The preview's Sprite-level URL authentication is still enabled until the GitHub deployment workflow can apply the public-preview setting with its scoped `SPRITE_TOKEN`.

## GitHub-to-Sprites deployment

The deployment workflow is `.github/workflows/deploy-sprites.yml`; the old Fly app deployment workflow has been removed. It checks out the repository, packages source while excluding local environment files, transfers it to the fixed Sprite, validates Python, restarts the HTTP service, sets the landing URL to public, and verifies the UI and protected routes.

Create a short-lived, Sprite-scoped token from a logged-in Fly CLI session and store it only as the GitHub repository Actions secret `SPRITE_TOKEN`:

```bash
fly tokens create sprites --org tanisha-490 --name hack-win-github-actions --expiry 2160h --sprite mcp-hack-win-pr9=exec,fs,services,start,update
```

The token is limited to this Sprite and the actions needed for deployment. Do not paste it into chat or commit it.

## Runtime and isolation

- The intended container entrypoint in `start.sh` launches the isolated runner with an empty environment, then starts the web process as the unprivileged `pwuser`.
- The allowlisted skill documents under `skills/` are copied into the container for the Builder, Security & Engineering Quality, and UI & Tests roles.
- Provider credentials remain server-side and are encrypted by the vault.
- Agent actions retain explicit approval gates. Registration and external submission remain manual.
- The landing entry point uses a per-response CSP nonce and allows only the Cloudflare Turnstile origin required by the widget. No `unsafe-inline` script policy is added.
- Turnstile verification is bounded by request size, rate-limited before OAuth, and fails closed on upstream errors.

The current Sprite preview is running the web UI directly; the isolated privileged runner and full builder execution have not yet been enabled or validated on this Sprite. Do not treat the preview as a complete production workspace until that boundary is restored and tested.

## Persistence warning

The current Sprite preview stores SQLite state and workspace files under `/home/sprite/.local/state/hackwin` on the Sprite's persistent filesystem. No independent backup or restore procedure has been verified. Use checkpoints and a tested backup/restore plan before storing important project data.

## Local checks

From the repository root:

```bash
python -m unittest discover -s hackwin -p 'test_*.py'
ruff check hackwin
bandit -q -r hackwin
```

The production container image is built from the root `Dockerfile`; the isolated Playwright tester image is built separately from `hackwin/Dockerfile.tester`.
