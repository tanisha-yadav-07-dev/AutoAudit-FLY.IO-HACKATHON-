# AutoAudit architecture

## Product contract

AutoAudit inspects authorized web applications and their source repositories. It correlates browser-observed behaviour with frontend components, API routes, backend services, database policies and dependency metadata. It reports only evidence-backed findings and proposes minimal repairs for explicit approval.

It does not claim that a finite scan proves an application is bug-free or secure.

## Inspection dimensions

### Browser and UX
- A viewport matrix and DOM evidence evaluator are implemented for overflow, unnamed controls, touch-target size and broken visible images.
- Inventory buttons, links, inputs, forms, dialogs, menus and other interactive controls once a Playwright page is supplied.
- Interaction planner classifies controls; it does not click them yet.
- Record console errors, failed requests, redirects and runtime exceptions.
- Test non-destructive interactions automatically.
- Require explicit test accounts and sandbox mode before submitting forms or triggering state-changing actions.
- Capture desktop, tablet and mobile viewports: 1440x900, 1024x768, 768x1024, 390x844, 360x800 and 320x720.
- Report exact viewport, URL, selector, screenshot/evidence reference and reproducibility.

### Full-stack correlation
Map:
`page -> component -> browser event -> network request -> API route -> service -> database query/policy -> external dependency`

A UI symptom is not assigned a backend root cause until evidence links the layers. When source access or runtime traces are unavailable, label the cause as inferred or unknown.

### Source and backend inspection
- Static repository configuration analysis identifies framework, language, package manager, build scripts, route indicators and environment-variable names without printing secret values.
- Deep source-to-runtime tracing remains future work.
- Detect likely backend services, database clients, auth providers and webhook handlers.
- Inspect migrations, ORM schemas and access-control policies when repository access permits.
- Never claim to know deployed environment values from source code alone.

### Security
- Static analysis, dependency scanning, secret detection and safe dynamic checks.
- Authorization tests use dedicated test identities and synthetic records.
- Active tests require proof of ownership/authorization and must target an approved environment.
- Never exploit third-party systems or use real customer records.
- Findings include severity, confidence, evidence, affected asset, reproduction steps and remediation.

## Responsive inspection

Use explicit viewport profiles, not labels alone:
- Desktop: 1440x900 and 1280x800.
- Tablet: 1024x768 and 768x1024.
- Mobile: 390x844, 360x800 and 320x720.

Measure horizontal overflow, clipped elements, overlap, tap-target size, text wrapping, navigation reachability, modal fit, image sizing and layout shifts. A screenshot comparison is evidence, not a complete usability judgment.

## Repair protocol

1. Create an immutable audit snapshot and record the repository commit SHA.
2. Clone into a disposable, unprivileged worker.
3. Inspect files without executing project code.
4. Execute build/test scripts only after sandbox policy is applied.
5. Generate a minimal patch on a dedicated branch.
6. Display diff, rationale, affected files, risks and tests.
7. Obtain explicit user approval for that exact patch and base commit.
8. Apply only the approved patch.
9. Run tests and repeat the failing browser journey.
10. Open a pull request; never merge automatically.

Approval is invalidated if the base commit changes or the patch changes after approval.

## Fly.io Sprites

The agent runtime must run inside a Fly.io Sprite for the hackathon. Use Sprites 2 and a current supported SDK/CLI. The Sprite's GitHub connector should be granted least-privilege repository access through Fly's connector policy. Do not put a GitHub personal access token in the Sprite or repository.

Use a separate, disposable execution Sprite (or forked workspace) for untrusted repository builds and browser testing. The control/orchestrator Sprite should not run repository scripts.

## Current implementation status

The current API and analysis modules are a foundation only:
- Health endpoints and bounded request bodies.
- Trusted-host/CORS configuration and security response headers.
- Target URL preflight validation.
- Responsive viewport profiles and DOM evidence evaluation (not yet wired to a live Playwright runner).
- Static repository configuration analysis and safe interaction planning.
- Fly GitHub connector metadata check (must be run inside a configured Sprite).
- Audit creation intentionally returns `AUDIT_ENGINE_NOT_READY`.

No browser scan, responsive assessment, source clone, vulnerability scan or repair is currently implemented.
