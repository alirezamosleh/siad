import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

# Mock pydantic if running outside venv
if "pydantic" not in sys.modules:
    mock_pydantic = MagicMock()
    class DummyBaseModel:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)
    mock_pydantic.BaseModel = DummyBaseModel
    mock_pydantic.Field = lambda *args, **kwargs: None
    sys.modules["pydantic"] = mock_pydantic

if "pydantic_settings" not in sys.modules:
    mock_pydantic_settings = MagicMock()
    class DummySettings:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)
    mock_pydantic_settings.BaseSettings = DummySettings
    mock_pydantic_settings.SettingsConfigDict = lambda **kwargs: {}
    sys.modules["pydantic_settings"] = mock_pydantic_settings

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jinja2 import Environment, FileSystemLoader

class TestLoginTemplate(unittest.TestCase):
    def setUp(self):
        templates_dir = Path(__file__).resolve().parent.parent / "app" / "templates"
        self.env = Environment(loader=FileSystemLoader(str(templates_dir)))
        self.template = self.env.get_template("login.html")

    def test_direct_mode_structure(self):
        html = self.template.render(
            app_name=" دانشکده هدی",
            wantsurl="http://localhost:8080/my/",
            usw_enabled=True,
            oauth_mode=False,
            error_message=None
        )

        # Style & Visual Theme
        self.assertIn("/static/style.css", html)
        self.assertIn("/static/auth.js", html)
        self.assertIn("id=\"mascot\"", html)
        self.assertIn("id=\"mascot-bubble\"", html)
        self.assertIn("سلام دخترم", html)
        self.assertIn("class=\"petals\"", html)

        # Side-by-Side News Box on the Right
        self.assertIn("class=\"news-box\"", html)
        self.assertIn("id=\"newsList\"", html)
        self.assertIn("id=\"newsSearch\"", html)
        self.assertIn("id=\"newsDialog\"", html)

        # Two Tabs
        self.assertIn("id=\"tab-password-btn\"", html)
        self.assertIn("id=\"tab-otp-btn\"", html)
        self.assertIn("id=\"password-panel\"", html)
        self.assertIn("id=\"otp-panel\"", html)

        # Direct Login Form & Fields
        self.assertIn("id=\"login-form\"", html)
        self.assertNotIn("id=\"oauth-login-form\"", html)
        self.assertIn("name=\"user_type\"", html)
        self.assertIn("value=\"student\"", html)
        self.assertIn("class=\"user-type-toggle\"", html)
        self.assertIn("data-value=\"student\"", html)
        self.assertIn("data-value=\"teacher\"", html)
        self.assertIn("data-value=\"local\"", html)
        self.assertIn("دانشجو", html)
        self.assertIn("استاد", html)
        self.assertIn("کارمند", html)
        self.assertIn("id=\"username\"", html)
        self.assertIn("id=\"password\"", html)
        self.assertIn("id=\"eye\"", html)
        self.assertIn("id=\"login-btn\"", html)
        self.assertIn("id=\"wantsurl\"", html)

        # OTP Form & Fields
        self.assertIn("id=\"otp-login-form\"", html)
        self.assertIn("id=\"otp-username\"", html)
        self.assertIn("id=\"btn-send-otp\"", html)
        self.assertIn("id=\"otp-code\"", html)
        self.assertIn("id=\"otp-timer\"", html)
        self.assertIn("id=\"otp-submit-btn\"", html)

        # USW & Alert
        self.assertIn("<a href=\"/auth/usw/login", html)
        self.assertIn("id=\"alert-box\"", html)

    def test_oauth_mode_structure(self):
        html = self.template.render(
            app_name=" دانشکده هدی",
            client_id="moodle_client",
            redirect_uri="http://localhost:8080/admin/oauth2callback.php",
            state="test_state_123",
            scope="openid profile email",
            usw_enabled=False,
            oauth_mode=True,
            error_message="خطای آزمایشی"
        )

        # OAuth Form & Action
        self.assertIn("id=\"oauth-login-form\"", html)
        self.assertIn("action=\"/oauth/authorize\"", html)
        self.assertNotIn("id=\"login-form\"", html)
        self.assertIn("name=\"user_type\"", html)
        self.assertIn("value=\"student\"", html)
        self.assertIn("name=\"client_id\" value=\"moodle_client\"", html)
        self.assertIn("name=\"redirect_uri\" value=\"http://localhost:8080/admin/oauth2callback.php\"", html)
        self.assertIn("name=\"state\" value=\"test_state_123\"", html)
        self.assertIn("name=\"scope\" value=\"openid profile email\"", html)

        # Server error message
        self.assertIn("خطای آزمایشی", html)

        # USW disabled
        self.assertNotIn("<a href=\"/auth/usw/login", html)

if __name__ == "__main__":
    unittest.main()
