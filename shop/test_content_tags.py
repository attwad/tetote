import os
from unittest.mock import patch, mock_open
from django.test import TestCase
from django.utils import translation
from shop.templatetags.content_tags import include_content


class ContentTagsTest(TestCase):
    def setUp(self):
        self.slug = "test_page"
        # We need to mock settings.TEMPLATES[0]["DIRS"][0]
        # but since we are mocking os.path.exists and open,
        # the actual value of templates_dir doesn't matter much for the logic.

    @patch("os.path.exists")
    @patch(
        "builtins.open",
        new_callable=mock_open,
        read_data="# Hello\nThis is test content.",
    )
    def test_include_content_en(self, mock_file, mock_exists):
        """Test including English content when it exists."""
        # Setup: 'en.md' exists
        mock_exists.side_effect = lambda path: path.endswith("en.md")

        with translation.override("en"):
            result = include_content(self.slug)

        self.assertIn("<h1>Hello</h1>", result)
        self.assertIn("<p>This is test content.</p>", result)
        # Verify it looked for the correct file
        expected_path = os.path.join("shop", "content", self.slug, "en.md")
        self.assertTrue(
            any(expected_path in call[0][0] for call in mock_exists.call_args_list)
        )

    @patch("os.path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data="# Bonjour")
    def test_include_content_fr(self, mock_file, mock_exists):
        """Test including French content when it exists."""
        # Setup: 'fr.md' exists
        mock_exists.side_effect = lambda path: path.endswith("fr.md")

        with translation.override("fr"):
            result = include_content(self.slug)

        self.assertIn("<h1>Bonjour</h1>", result)
        expected_path = os.path.join("shop", "content", self.slug, "fr.md")
        self.assertTrue(
            any(expected_path in call[0][0] for call in mock_exists.call_args_list)
        )

    @patch("os.path.exists")
    @patch("builtins.open", new_callable=mock_open, read_data="# English Fallback")
    def test_include_content_fallback(self, mock_file, mock_exists):
        """Test fallback to English when requested language is missing."""
        # Setup: 'de.md' does NOT exist, but 'en.md' DOES exist
        mock_exists.side_effect = lambda path: path.endswith("en.md")

        with translation.override("de"):
            result = include_content(self.slug)

        self.assertIn("<h1>English Fallback</h1>", result)

        # Count calls that actually target our content directory
        content_calls = [
            call
            for call in mock_exists.call_args_list
            if os.path.join("shop", "content", self.slug) in call[0][0]
        ]
        self.assertEqual(len(content_calls), 2)

    @patch("os.path.exists")
    def test_include_content_not_found(self, mock_exists):
        """Test result when neither specific language nor English exists."""
        # Setup: Nothing exists
        mock_exists.return_value = False

        with translation.override("ja"):
            result = include_content(self.slug)

        self.assertEqual(result, f"Content not found for {self.slug} (ja)")

    def test_markdown_formatting(self):
        """Verify complex markdown renders correctly through the tag."""
        content = "## Subtitle\n- Item 1\n- Item 2\n\n**Bold**"
        with patch("os.path.exists", return_value=True):
            with patch("builtins.open", mock_open(read_data=content)):
                result = include_content(self.slug)

        self.assertIn("<h2>Subtitle</h2>", result)
        self.assertIn("<ul>", result)
        self.assertIn("<li>Item 1</li>", result)
        self.assertIn("<strong>Bold</strong>", result)


class MarkdownAndSecurityTests(TestCase):
    def test_markdownify_sanitizes_xss_and_handles_empty(self):
        from shop.templatetags.markdown_extras import markdownify

        self.assertEqual(markdownify(None), "")
        self.assertEqual(markdownify(""), "")

        dirty = (
            "# Title\n\n"
            "<script>alert('xss')</script>"
            '<img src="/media/pic.jpg" onerror="alert(1)">'
            "[bad](javascript:alert(1)) "
            "[good](https://example.com)"
        )
        cleaned = str(markdownify(dirty))
        self.assertIn("<h1>Title</h1>", cleaned)
        self.assertIn('src="/media/pic.jpg"', cleaned)
        self.assertIn('href="https://example.com"', cleaned)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn("onerror", cleaned)
        self.assertNotIn("javascript:", cleaned)

    def test_markdownx_endpoints_require_staff(self):
        from django.conf import settings
        from django.contrib.auth.models import User
        from django.urls import reverse

        upload_url = reverse("markdownx_upload")
        markdownify_url = reverse("markdownx_markdownify")

        # SVG must not be allowed and max size must be bounded
        self.assertNotIn("image/svg+xml", settings.MARKDOWNX_UPLOAD_CONTENT_TYPES)
        self.assertLessEqual(settings.MARKDOWNX_UPLOAD_MAX_SIZE, 5 * 1024 * 1024)

        # Anonymous users are redirected to admin login
        self.assertEqual(self.client.post(upload_url).status_code, 302)
        self.assertEqual(
            self.client.post(markdownify_url, {"content": "**hi**"}).status_code, 302
        )

        # Non-staff authenticated users are redirected to admin login
        normal_user = User.objects.create_user(
            username="normal_md", password="password", is_staff=False
        )
        self.client.force_login(normal_user)
        self.assertEqual(self.client.post(upload_url).status_code, 302)
        self.assertEqual(
            self.client.post(markdownify_url, {"content": "**hi**"}).status_code, 302
        )

        # Staff users can access markdownx_markdownify
        staff_user = User.objects.create_user(
            username="staff_md", password="password", is_staff=True
        )
        self.client.force_login(staff_user)
        resp = self.client.post(markdownify_url, {"content": "**hello**"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("<strong>hello</strong>", resp.content.decode())
