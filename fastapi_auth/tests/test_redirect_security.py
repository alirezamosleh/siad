import unittest
from unittest.mock import patch
from types import SimpleNamespace

from app.security import is_safe_redirect_url, is_valid_oauth_redirect_uri


def _mock_settings(**overrides):
    defaults = {
        "DEBUG": False,
        "MOODLE_URL": "https://siad.hu.jz.ac.ir",
        "AUTH_SERVICE_URL": "https://auth.hu.jz.ac.ir",
        "OAUTH_REDIRECT_URIS": "https://siad.hu.jz.ac.ir/admin/oauth2callback.php",
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class RedirectSecurityTests(unittest.TestCase):
    def test_userinfo_bypass_blocked(self):
        with patch("app.security.get_settings", return_value=_mock_settings()):
            evil = "https://siad.hu.jz.ac.ir:443@evil.com/steal"
            self.assertFalse(is_safe_redirect_url(evil))
            self.assertFalse(is_valid_oauth_redirect_uri(evil))
            self.assertFalse(is_safe_redirect_url("https://@siad.hu.jz.ac.ir/my/"))
            self.assertFalse(is_safe_redirect_url("https://user@siad.hu.jz.ac.ir/my/"))

    def test_javascript_and_non_https_schemes_blocked_in_production(self):
        with patch("app.security.get_settings", return_value=_mock_settings(DEBUG=False)):
            xss_url = "javascript://siad.hu.jz.ac.ir/%0aalert(1)"
            self.assertFalse(is_safe_redirect_url(xss_url))
            self.assertFalse(is_valid_oauth_redirect_uri(xss_url))
            self.assertFalse(is_safe_redirect_url("data:text/html,<script>alert(1)</script>"))
            self.assertFalse(is_safe_redirect_url("http://siad.hu.jz.ac.ir/my/"))
            self.assertTrue(is_safe_redirect_url("https://siad.hu.jz.ac.ir/course/view.php?id=10"))
            self.assertTrue(is_safe_redirect_url("/course/view.php?id=10"))
            self.assertFalse(is_safe_redirect_url("//evil.com/path"))
            self.assertFalse(is_safe_redirect_url("/\\evil.com/path"))

    def test_localhost_only_allowed_when_debug_true(self):
        with patch("app.security.get_settings", return_value=_mock_settings(DEBUG=False)):
            self.assertFalse(is_safe_redirect_url("http://localhost:8080/my/"))
            self.assertFalse(is_safe_redirect_url("https://localhost:8080/my/"))
            self.assertFalse(is_safe_redirect_url("https://127.0.0.1/my/"))

        with patch(
            "app.security.get_settings",
            return_value=_mock_settings(
                DEBUG=True,
                MOODLE_URL="http://localhost:8080",
                OAUTH_REDIRECT_URIS="http://localhost:8080/admin/oauth2callback.php",
            ),
        ):
            self.assertTrue(is_safe_redirect_url("http://localhost:8080/my/"))
            self.assertTrue(is_safe_redirect_url("http://127.0.0.1:8080/my/"))
            self.assertTrue(is_valid_oauth_redirect_uri("http://localhost:8080/admin/oauth2callback.php"))

    def test_oauth_redirect_uri_requires_exact_match(self):
        with patch("app.security.get_settings", return_value=_mock_settings(DEBUG=False)):
            self.assertTrue(is_valid_oauth_redirect_uri("https://siad.hu.jz.ac.ir/admin/oauth2callback.php"))
            self.assertFalse(is_valid_oauth_redirect_uri("https://siad.hu.jz.ac.ir/my/"))
            self.assertFalse(is_valid_oauth_redirect_uri("https://siad.hu.jz.ac.ir/admin/oauth2callback.php?foo=bar"))
            self.assertFalse(is_valid_oauth_redirect_uri("https://siad.hu.jz.ac.ir/admin/oauth2callback.php#frag"))
            self.assertFalse(is_valid_oauth_redirect_uri("/admin/oauth2callback.php"))


if __name__ == "__main__":
    unittest.main()
