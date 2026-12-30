# Backend configuration

## Current environment variables

| Variable | Required | Meaning |
|---|---:|---|
| `APP_NAME` | No | API service name; defaults to AutoAudit. |
| `APP_ENV` | No | `development`, `test` or `production`; defaults to development. |
| `LOG_LEVEL` | No | Logging threshold. |
| `API_PREFIX` | No | Versioned API prefix; defaults to `/v1`. |
| `ALLOWED_HOSTS` | Production | Comma-separated exact API hostnames accepted by the Host header middleware. Configure the deployed Fly hostname. Production rejects the local development defaults. Never use `*`. |
| `CORS_ORIGINS` | For browser UI | Comma-separated exact frontend origins. Never use `*`. |
| `ENABLE_API_DOCS` | No | Enables Swagger only in development. |
| `DNS_LOOKUP_TIMEOUT_SECONDS` | No | DNS preflight timeout, 0–10 seconds. |
| `MAX_REQUEST_BODY_BYTES` | No | Streaming request-body limit. |

Copy `.env.example` to `.env` for local development. Never commit `.env`.

## Not yet configured

These are deliberately not fake environment variables. They will be introduced only with their corresponding implementation:
- Fly Sprites runtime and connector access.
- Durable job queue and audit-result storage.
- Isolated browser worker and egress proxy.
- User authentication, project ownership and authorization.
- Distributed rate limiting.
- Model/provider connection.
- GitHub branch and pull-request workflow.
- Frontend deployment origin.

## Fly.io setup direction

1. Create a Fly.io Sprites 2 Sprite for the AutoAudit agent runtime.
2. In the Fly organization dashboard, add the GitHub connector and authorize only the required repository scopes.
3. Restrict connector access to the named AutoAudit Sprite; do not allow every Sprite by default.
4. Inside the Sprite run `sprite-env connectors find github` and verify `match: connected`.
5. Use the connector gateway URL returned by the CLI. Do not add an Authorization header; Fly attaches the credential.
6. Use a separate disposable Sprite for repository execution and browser testing.
7. Apply a deny-by-default network policy to execution workers; allow only explicitly required package registries and approved test targets.
8. Keep production credentials out of all audit workers.

See the official Fly.io Sprites 2 connector and SDK documentation before configuring the runtime:
- https://docs.fly.io/sprites/sprites-2/connectors
- https://docs.fly.io/sprites/sprites-2/sdks

## Production launch blockers

Do not expose audit creation publicly until authentication, per-project authorization, distributed rate limits, job isolation, connection-time SSRF protection, durable job storage and abuse monitoring are implemented and tested.
