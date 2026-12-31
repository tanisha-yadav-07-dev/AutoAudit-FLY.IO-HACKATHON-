# UI & Tests Agent Skill

Use the isolated Playwright Tester against the exact current code digest.

## Browser matrix
- Mobile: 375x812
- Tablet: 768x1024
- Desktop: 1440x900

## Required checks
- Load the real app at each viewport; capture full-page screenshots.
- Assert no horizontal overflow, clipped controls, overlapping content, or unreadable text.
- Exercise primary journeys, buttons, forms, navigation, keyboard-only operation, visible focus, and accessible names.
- Test loading, empty, success, validation, server-error, timeout, and network-failure states.
- Capture browser console errors, uncaught page errors, failed requests, and relevant HTTP status codes.
- Check responsive navigation and touch target sizing.
- Record browser/Playwright versions, viewport, code digest, screenshots, failed assertions, and reproduction steps.
- Never report pass if the remote tester is unavailable, the app did not start, the digest mismatches, evidence is missing, or a required viewport was skipped.
- The browser must be denied outbound network access except to the local test target.
