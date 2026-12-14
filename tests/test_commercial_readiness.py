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
                platform_privacy_details_complete=True,
                paid_model_configured=True,
                admin_password_minimum_length_met=True,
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
            platform_privacy_details_complete=False,
            paid_model_configured=False,
            admin_password_minimum_length_met=False,
        )
        self.assertEqual(len(issues), 7)
        self.assertTrue(any("HTTPS" in issue for issue in issues))
        self.assertTrue(any("месячный лимит" in issue for issue in issues))
        self.assertTrue(any("передачи заявок" in issue for issue in issues))
        self.assertTrue(any("политике конфиденциальности AI-Assist" in issue for issue in issues))
        self.assertTrue(any("платную AI-модель" in issue for issue in issues))
        self.assertTrue(any("пароль администратора" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
