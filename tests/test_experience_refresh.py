"""Regression tests for the AI-Assist experience refresh."""
import unittest

from pathlib import Path

from ai_widget_server import HTML_PAGE


ROOT = Path(__file__).resolve().parents[1]


class ExperienceRefreshTests(unittest.TestCase):
    def test_landing_has_progress_and_product_proof_rail(self):
        self.assertIn('class="scroll-progress"', HTML_PAGE)
        self.assertIn('class="proof-rail"', HTML_PAGE)
        self.assertIn('aria-label="Ключевые возможности AI-Assist"', HTML_PAGE)

    def test_landing_demo_is_accessible_and_serializes_requests(self):
        self.assertIn('role="tablist"', HTML_PAGE)
        self.assertIn('aria-selected="true"', HTML_PAGE)
        self.assertIn('aria-live="polite"', HTML_PAGE)
        self.assertIn('let heroBusy = false', HTML_PAGE)
        self.assertIn('new AbortController()', HTML_PAGE)

    def test_landing_motion_is_reduced_motion_aware(self):
        self.assertIn('IntersectionObserver', HTML_PAGE)
        self.assertIn('prefers-reduced-motion: reduce', HTML_PAGE)
        self.assertIn('html.js-reveal .reveal.is-visible', HTML_PAGE)

    def test_admin_shows_the_eight_step_onboarding_total(self):
        admin = (ROOT / "admin.html").read_text(encoding="utf-8")
        self.assertIn("/ 8 этапов выполнено", admin)
        self.assertIn("aria-current', 'page'", admin)
        self.assertIn("@keyframes workspace-view-in", admin)

    def test_embedded_widget_has_unique_labels_and_bounded_requests(self):
        widget = (ROOT / "widget.js").read_text(encoding="utf-8")
        self.assertNotIn('id="aaw-sr"', widget)
        self.assertIn('class="aaw-sr"', widget)
        self.assertIn("new AbortController()", widget)
        self.assertIn("aria-expanded", widget)
        self.assertIn("@keyframes aaw-message-in", widget)


if __name__ == "__main__":
    unittest.main()
