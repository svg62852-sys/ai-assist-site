"""Commercial activation guard tests."""
import unittest

from admin_panel import ONBOARDING_CHECKLIST_KEYS, company_activation_issues


class CommercialActivationTests(unittest.TestCase):
    def complete_checklist(self):
        return {key: True for key in ONBOARDING_CHECKLIST_KEYS}

    def test_complete_company_can_pass_operational_activation_gate(self):
        self.assertEqual(
            company_activation_issues(
                "https://detail.example/privacy",
                ["https://detail.example"],
                500,
                self.complete_checklist(),
            ),
            [],
        )

    def test_activation_gate_rejects_missing_privacy_domain_limit_and_handoff(self):
        checklist = self.complete_checklist()
        checklist["lead_handoff"] = False
        issues = company_activation_issues(
            "http://detail.example/privacy",
            [],
            0,
            checklist,
        )
        self.assertEqual(len(issues), 4)
        self.assertTrue(any("HTTPS" in issue for issue in issues))
        self.assertTrue(any("месячный лимит" in issue for issue in issues))
        self.assertTrue(any("передачи заявок" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
