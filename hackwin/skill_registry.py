"""Allowlisted skill loader for the six Hackathon Win agent roles.

Only repository-owned, fixed skill paths can be loaded. Model output and
hackathon/web content never select a skill path or change this mapping.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "skills"
MAX_SKILL_BYTES = 24_000

ROLE_SKILLS = {
    "discovery": (),
    "idea_conceiver": (),
    "builder": ("tdd-workflow",),
    "security_quality": ("security-review", "verification-loop"),
    "ui_tests": ("e2e-testing", "verification-loop"),
    # Playwright's evidence-handling rules are useful for screenshots/traces.
    # This is not an Arcade integration; the Arcade skill file is not present.
    "demo_video": ("e2e-testing",),
}

ROLE_GUIDANCE = {
    "discovery": (
        "DISCOVERY AGENT: Search for currently open hackathons and use official "
        "organiser rules as the source of truth. Record source URLs and retrieval "
        "date for deadlines, fees, age, country, team-size and submission rules. "
        "Unknown means unknown; do not infer eligibility. Refresh on the configured "
        "three-hour schedule only after a scheduler is separately enabled. "
        "Never register, pay, or submit."
    ),
    "idea_conceiver": (
        "IDEA CONCEIVER: Compare the challenge rubric with documented past winners. "
        "Generate distinct concepts, score novelty, feasibility, judge fit, user value "
        "and demo clarity, then try to falsify the strongest concept. Identify the "
        "riskiest assumption and a small MVP experiment. Produce a proposed brief, "
        "architecture, milestones and acceptance criteria for human approval; do not "
        "silently approve or start implementation."
    ),
    "builder": (
        "BUILDER: Implement only the approved scope in the explicitly selected "
        "repository/workspace. Use TDD, small changes, deterministic validation, "
        "no embedded credentials, and least-privilege tool access. Never push, merge, "
        "deploy, or change repository permissions without a separate explicit approval."
    ),
    "security_quality": (
        "SECURITY & ENGINEERING QUALITY: Independently review the Builder output. "
        "Threat-model trust boundaries and check authentication/authorization, "
        "tenant isolation, injection, XSS, CSRF, SSRF, path traversal, secrets, "
        "dependencies, rate limits, logging, privacy and failure handling. Findings "
        "must cite file/line and reproducible evidence. A model's self-review is not "
        "proof; run deterministic checks and report unresolved risks."
    ),
    "ui_tests": (
        "UI & TESTS: Use Playwright against an explicitly verified local or dedicated "
        "synthetic test target only. Cover desktop, tablet, mobile, keyboard, "
        "accessibility, navigation, critical journeys and negative/error states. "
        "Do not run state-changing tests against production or real accounts. Keep "
        "traces/screenshots local unless their contents are inspected and approved."
    ),
    "demo_video": (
        "DEMO VIDEO & SHORT INTRO: Prepare a truthful storyboard, concise narration, "
        "click-by-click capture plan and submission checklist from verified product "
        "behavior. Never invent features or claim a video has been rendered when only "
        "a plan exists. The uploaded Arcade-specific skill was not found in the "
        "available skill files; do not claim Arcade automation until that skill and "
        "its supported interface are added and verified."
    ),
}


def load_skill(name):
    if name not in {"tdd-workflow", "e2e-testing", "verification-loop", "security-review"}:
        raise ValueError("Unknown skill")
    path = ROOT / name / "SKILL.md"
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("Required skill file is missing: " + name)
    if path.stat().st_size > MAX_SKILL_BYTES:
        raise RuntimeError("Skill file exceeds the configured size limit: " + name)
    return path.read_text(encoding="utf-8")


def agent_context(role):
    if role not in ROLE_SKILLS:
        raise ValueError("Unknown agent role")
    parts = ["ROLE CONTRACT\n" + ROLE_GUIDANCE[role]]
    for name in ROLE_SKILLS[role]:
        parts.append("APPLICABLE SKILL: " + name + "\n" + load_skill(name))
    return "\n\n".join(parts)


def skill_manifest():
    return {role: list(skills) for role, skills in ROLE_SKILLS.items()}
