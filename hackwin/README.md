# Hackathon Win — public landing prototype

This branch changes the deployed entry point to a public, read-only landing page.

## Public experience

- No password, account, Turnstile challenge, API key, or login is required to view the landing page.
- The hero contains an interactive word-search puzzle.
- The six-agent workflow is presented as a horizontal scroll sequence on desktop and a touch-scroll card rail on smaller screens.
- A navigation drawer and light/dark theme control are included.
- A cookie-preference notice offers Accept, Reject, and a readable policy; it stores only the preference in browser local storage. The page currently sets no HTTP cookies and loads no optional analytics or advertising trackers.
- The page uses local HTML, CSS and JavaScript only; it loads no third-party scripts, fonts, images, analytics, or remote assets.

## Security boundary

The current runtime starts only `public.py`. It serves `/` and `/healthz`; other paths return 404 and POST requests return 405. It does not start the legacy workspace server, runner, provider vault, agent execution, or repository operations. No credentials are required to render this public page.

**This is a public UI prototype, not yet the multi-user Hackathon Win product.** User accounts, per-user model configuration, GitHub App authorization, isolated project workspaces, agent execution, durable tenant-scoped storage, and approval workflows must be implemented and independently tested before they are exposed.

## Runtime

The Docker image still contains legacy modules for preservation and review, but the entrypoint does not import or launch them. They are not reachable through the public landing server. Do not assume they are safe for multi-user use: the old owner console uses shared state and a single-owner password design and is intentionally not part of this runtime.

The container runs the public server as the unprivileged `pwuser` account. The page applies a per-response CSP nonce and security headers. It has no write routes and no access to project data or secrets.

## Local preview

From `hackwin/`:

```bash
python public.py
```

Open `http://127.0.0.1:8080`.

## Before enabling the product workspace

1. Implement individual user authentication and server-side authorization.
2. Enforce tenant ownership on every project, file, event, and agent action.
3. Implement a GitHub App so each customer grants access only to selected repositories.
4. Use isolated, disposable build/test environments and short-lived scoped credentials.
5. Store model credentials encrypted per user; never expose them to browser code or agent prompts unnecessarily.
6. Add rate limits, audit events, CSRF protection, strict origin validation, and abuse controls to every state-changing route.
7. Run unit, integration, browser, dependency, and security tests before deployment.
8. Require explicit user approval before pushing, merging, deploying, or submitting externally.
