"""Regression checks for the AI-Assist cross-surface design system."""
from pathlib import Path
import unittest

from ai_widget_server import HTML_PAGE

ROOT = Path(__file__).resolve().parents[1]


class DesignSystemTests(unittest.TestCase):
    def test_public_landing_uses_editorial_palette_not_ambient_ai_decor(self):
        self.assertIn("--bg:#f4f1e8", HTML_PAGE)
        self.assertIn("body::before{display:none!important}", HTML_PAGE)
        self.assertIn(".hero::before,.hero::after{display:none!important}", HTML_PAGE)
        self.assertIn('font-family:Georgia,"Times New Roman",serif', HTML_PAGE)
        self.assertIn('content="#f4f1e8"', HTML_PAGE)

    def test_mobile_navigation_and_reduced_motion_are_preserved(self):
        self.assertIn('id="nav-toggle"', HTML_PAGE)
        self.assertIn(".nav-links.is-open", HTML_PAGE)
        self.assertIn("@media(prefers-reduced-motion:reduce)", HTML_PAGE)

    def test_admin_keeps_all_views_and_mobile_single_column_layout(self):
        admin = (ROOT / "admin.html").read_text(encoding="utf-8")
        for view in ("overview", "clients", "editor", "leads", "audit", "system"):
            self.assertIn(f'id="view-{view}"', admin)
        self.assertIn("@media(max-width:820px){.shell{grid-template-columns:1fr}", admin)
        self.assertIn("button:focus-visible", admin)
        self.assertIn('content="#284b36"', admin)

    def test_widget_keeps_public_api_and_tenant_theme_support(self):
        widget = (ROOT / "widget.js").read_text(encoding="utf-8")
        self.assertIn("/api/chat", widget)
        self.assertIn("/api/lead", widget)
        self.assertIn("--aaw-color", widget)
        self.assertIn("aaw-privacy-note", widget)

    def test_privacy_page_retains_legal_placeholders(self):
        privacy = (ROOT / "privacy.html").read_text(encoding="utf-8")
        self.assertIn("[укажите полное имя или юридическое наименование]", privacy)
        self.assertIn("Quiet editorial treatment", privacy)


if __name__ == "__main__":
    unittest.main()
