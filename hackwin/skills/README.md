# Agent skill registry

These are the four distinct uploaded skill documents, preserved under stable,
descriptive paths:

- `tdd-workflow/SKILL.md` — Builder's test-first implementation workflow.
- `security-review/SKILL.md` — Security & Engineering Quality review.
- `verification-loop/SKILL.md` — post-change checks and evidence report.
- `e2e-testing/SKILL.md` — Playwright UI, journey and artifact handling.

`SKILL (4).md` was byte-for-byte the same E2E skill as `SKILL (1).md`; it is
not registered twice.

## Six-agent assignment

| Agent | Role contract | Uploaded skill files |
|---|---|---|
| Discovery | Official-source hackathon discovery, eligibility and deadlines | None; domain contract in `skill_registry.py` |
| Idea Conceiver | Winner research, rubric fit, falsification, MVP and approval brief | None; domain contract in `skill_registry.py` |
| Builder | Approved repository implementation, TDD, scoped changes | TDD workflow |
| Security & Engineering Quality | Independent threat review and verification | Security review + verification loop |
| UI & Tests | Playwright desktop/tablet/mobile and negative journeys | E2E testing + verification loop |
| Demo Video & Short Intro | Verified storyboard, narration and capture checklist | E2E artifact-safety guidance only |

The Arcade-specific demo-video skill was not found in the uploaded skill
documents available in this repository. The Demo agent must not claim it can
operate Arcade or render a video until that exact skill file is added and its
supported interface is verified.

## Runtime boundary

The public landing page does not load or execute agents. Skill loading is
available to the legacy orchestration code, but that code remains disabled in
the public Fly runtime until per-user authentication, tenant isolation,
per-user encrypted model credentials and scoped repository authorization are
implemented and tested. Public visitors see the landing UI, not an admin or
password setup page. The skills are never selected by model output or by
untrusted hackathon/web content.
