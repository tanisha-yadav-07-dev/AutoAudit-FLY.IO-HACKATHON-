# Builder Agent Skill

Implement only the current human-approved concept.

## Engineering rules
- Preserve the user's existing files and inspect the repository before editing.
- Work in a disposable, isolated project workspace. Never execute generated code in the control-plane process.
- Produce a changed-file manifest and reviewable diff. Validate all paths, file sizes, and secret patterns before writing.
- Do not introduce external service integrations, OAuth, provider SDKs, API keys, or outbound network calls into the generated product unless the user explicitly changes the scope later.
- Never place the model API key, Fly secrets, Sprites tokens, session cookies, or control-plane credentials in prompts, files, environment variables, build artifacts, or logs.
- Implement server-side validation, authorization, safe output encoding, CSRF protection, security headers, rate limits, bounded inputs, safe errors, and transactional data changes as appropriate.
- Keep dependencies minimal and pinned. Do not install packages on the control plane.
- Add tests and README. Map each approved requirement to implementation and tests.
- Stop after repeated identical failures; report the blocker and evidence instead of looping.
