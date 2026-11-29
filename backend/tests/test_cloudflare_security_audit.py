"""Flask security-audit endpoint tests with a stubbed local model."""
import unittest
from unittest.mock import patch

from flask import Flask
from app.api.security_audit import security_audit_bp


class CloudflareAuditAPITests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config["TESTING"] = True
        app.register_blueprint(security_audit_bp, url_prefix="/api/security-audit")
        self.client = app.test_client()

    def test_unauthorized_role_rejected(self):
        with patch("app.api.security_audit.is_admin", return_value=False):
            self.assertEqual(self.client.get("/api/security-audit/capabilities").status_code, 403)
            response = self.client.post("/api/security-audit/chat", json={
                "prompt": "Auditá este código", "source": "print(1)",
                "confirmed_source_authorization": True,
            })
            self.assertEqual(response.status_code, 403)

    def test_missing_consent_rejected_before_model(self):
        with patch("app.api.security_audit.is_admin", return_value=True), patch(
            "app.api.security_audit.LLMClient"
        ) as client:
            response = self.client.post("/api/security-audit/chat", json={
                "prompt": "Auditá este código", "source": "print(1)",
            })
            self.assertEqual(response.status_code, 422)
            client.assert_not_called()

    def test_orientation_without_code_never_calls_model(self):
        with patch("app.api.security_audit.is_admin", return_value=True), patch(
            "app.api.security_audit.LLMClient"
        ) as client:
            response = self.client.post("/api/security-audit/chat", json={
                "prompt": "Auditá mi repositorio", "source": "",
                "confirmed_source_authorization": True,
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["data"]["mode"], "orientativo_sin_codigo")
            client.assert_not_called()

    def test_static_review_uses_stub_and_never_executes_code(self):
        with patch("app.api.security_audit.is_admin", return_value=True), patch(
            "app.api.security_audit.LLMClient"
        ) as client:
            client.return_value.chat.return_value = "Candidato: revisar acceso a los recursos. Estado: necesita validación."
            response = self.client.post("/api/security-audit/chat", json={
                "prompt": "Auditá este código", "source": "print('qa')",
                "confirmed_source_authorization": True,
            })
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.get_json()["data"]["findings_verified"])
            client.return_value.chat.assert_called_once()

    def test_capabilities_confirm_present_files(self):
        with patch("app.api.security_audit.is_admin", return_value=True):
            response = self.client.get("/api/security-audit/capabilities")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_json()["data"]["installed"])
            self.assertFalse(response.get_json()["data"]["active_scans"])


if __name__ == "__main__":
    unittest.main()
