import unittest

from skill_registry import ROLE_SKILLS, agent_context, load_skill, skill_manifest


class SkillRegistryTests(unittest.TestCase):
    def test_all_uploaded_skill_files_are_available(self):
        for name in ("tdd-workflow", "e2e-testing", "verification-loop", "security-review"):
            with self.subTest(skill=name):
                self.assertTrue(load_skill(name).startswith("---"))

    def test_builder_uses_tdd(self):
        self.assertEqual(ROLE_SKILLS["builder"], ("tdd-workflow",))
        self.assertIn("Test-Driven Development Workflow", agent_context("builder"))

    def test_security_agent_uses_security_and_verification(self):
        self.assertEqual(
            ROLE_SKILLS["security_quality"],
            ("security-review", "verification-loop"),
        )
        context = agent_context("security_quality")
        self.assertIn("Security Review Skill", context)
        self.assertIn("Verification Loop Skill", context)

    def test_ui_agent_uses_playwright_and_verification(self):
        self.assertEqual(
            ROLE_SKILLS["ui_tests"],
            ("e2e-testing", "verification-loop"),
        )
        context = agent_context("ui_tests")
        self.assertIn("Playwright", context)
        self.assertIn("Verification Loop Skill", context)

    def test_discovery_and_idea_have_domain_contracts_not_unrelated_skills(self):
        self.assertEqual(ROLE_SKILLS["discovery"], ())
        self.assertEqual(ROLE_SKILLS["idea_conceiver"], ())
        self.assertIn("official", agent_context("discovery").lower())
        self.assertIn("falsify", agent_context("idea_conceiver").lower())

    def test_demo_agent_does_not_claim_arcade_integration(self):
        context = agent_context("demo_video")
        self.assertIn("Arcade-specific skill was not found", context)
        self.assertIn("do not claim Arcade automation", context)

    def test_unknown_roles_and_skills_are_rejected(self):
        with self.assertRaises(ValueError):
            agent_context("../arbitrary")
        with self.assertRaises(ValueError):
            load_skill("../secrets")

    def test_manifest_is_fixed_and_does_not_expose_paths(self):
        manifest = skill_manifest()
        self.assertEqual(set(manifest), set(ROLE_SKILLS))
        self.assertTrue(all(isinstance(items, list) for items in manifest.values()))


if __name__ == "__main__":
    unittest.main()
