"""Authorization and exercise API tests; never contact a real security target."""
from contextlib import ExitStack
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from app.api import security_exercise as api
from app.services.research_approvals import ResearchApprovalStore
from app.services.security_exercise import SecurityExerciseStore
from app.services.security_telemetry import SecurityTelemetryStore


class SecurityExerciseApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = SecurityExerciseStore(self.temp.name)
        self.mandates = ResearchApprovalStore(self.temp.name)
        self.telemetry = SecurityTelemetryStore(self.temp.name)
        app = Flask(__name__)
        app.config["TESTING"] = True
        app.register_blueprint(api.security_exercise_bp, url_prefix="/api/security-exercises")
        self.client = app.test_client()
        self.admin = {"id": "admin-ci", "role": "administrator", "active": 1}
        self.researcher = {"id": "researcher-ci", "role": "researcher", "active": 1}
        self.other = {"id": "another-researcher", "role": "researcher", "active": 1}

    def tearDown(self):
        self.temp.cleanup()

    def _auth(self, user):
        return (
            patch.object(api, "is_admin", return_value=user["role"] == "administrator"),
            patch.object(api, "current_user", return_value=user),
            patch.object(api, "_store", return_value=self.store),
            patch.object(api, "_mandates", return_value=self.mandates),
            patch.object(api, "_metrics", return_value=self.telemetry),
            patch.object(api, "_read_bridge", return_value={
                "task_id": 1234, "approved": False, "approved_domain": "example.com",
                "mode": "passive_https", "checks": [],
            }),
            patch.object(api, "get_user", side_effect=lambda uid: self.researcher if uid == self.researcher["id"] else None),
            patch.object(api, "getangiru_context", return_value={"engine": "stride_reglas", "getangiru_status": "sin_contexto"}),
            patch.object(api, "_validate_task_link", return_value={"task_id": 1234, "mode": "passive_https", "approved_domain": ""}),
        )

    def _stack(self, user):
        stack = ExitStack()
        for ctx in self._auth(user):
            stack.enter_context(ctx)
        return stack

    def _create(self, target="example.com", task_id=1234):
        return self.client.post("/api/security-exercises/cases", json={
            "target": target, "objective": "Auditar vectores defensivos de seguridad",
            "task_id": task_id,
        })

    def _grant(self, *, allow_passive=True, researcher_id="researcher-ci", target="example.com", task=1234):
        return self.client.post("/api/security-exercises/approvals", json={
            "researcher_id": researcher_id, "target": target,
            "task_id": task, "expires_days": 30,
            "allow_passive": allow_passive,
        })

    def test_roles_and_only_admin_can_approve(self):
        with self._stack(self.other):
            self.assertEqual(self.client.post("/api/security-exercises/approvals", json={}).status_code, 403)
            self.assertEqual(self._create().status_code, 403)
            self.assertEqual(self.client.get("/api/security-exercises/capabilities").status_code, 200)
        with self._stack(self.admin):
            bad = self._grant(researcher_id="not-a-researcher")
            self.assertEqual(bad.status_code, 422)
            good = self._grant()
            self.assertEqual(good.status_code, 201, good.get_json())
            result = good.get_json()["data"]
            self.assertEqual(result["target"], "example.com")
            self.assertTrue(result["active"])
            self.assertEqual(result["administrator_id"], "admin-ci")
        with self._stack(self.researcher):
            denied = self.client.post("/api/security-exercises/approvals", json={
                "researcher_id": "researcher-ci", "target": "example.com",
                "task_id": 1234,
            })
            self.assertEqual(denied.status_code, 403)

    def test_one_grant_allows_model_without_ticket_or_extra_confirmation(self):
        with self._stack(self.admin):
            approved = self._grant()
            self.assertEqual(approved.status_code, 201)
            admin_case = self._create()
            self.assertEqual(admin_case.status_code, 201, admin_case.get_json())
        with self._stack(self.researcher):
            case = self._create()
            self.assertEqual(case.status_code, 201, case.get_json())
            self.assertEqual(case.get_json()["data"]["state"], "modelado")
            self.assertFalse(case.get_json()["data"]["ndt_status"]["approved"])
            for wrong_target, wrong_task in (("another.example.com", 1234), ("example.com", 9999)):
                denied = self._create(wrong_target, wrong_task)
                self.assertEqual(denied.status_code, 403)
            details = self.client.get("/api/security-exercises/cases")
            self.assertEqual(details.status_code, 200)
            self.assertEqual(len(details.get_json()["data"]), 1)

    def test_admin_rejects_missing_nandutest_task_before_grant(self):
        from app.services.security_exercise import NandutestTaskNotFound
        with self._stack(self.admin):
            with patch.object(api, "_validate_task_link", side_effect=NandutestTaskNotFound(
                    "La tarea Ñandutest #123456 no está disponible.")):
                response = self._grant(task=123456)
                self.assertEqual(response.status_code, 422, response.get_json())
                self.assertIn("#123456", response.get_json()["error"])
            self.assertEqual(self.mandates.list_all(), [])

    def test_admin_rejects_task_with_conflicting_domain(self):
        real_validator = api._validate_task_link
        with self._stack(self.admin):
            with patch.object(api, "_validate_task_link", side_effect=real_validator):
                with patch.object(api, "NandutestBridge") as bridge:
                    bridge.return_value.request.return_value = {
                        "task_id": 1234, "mode": "passive_https",
                        "approved_domain": "another.example.com",
                    }
                    result = self._grant()
                    self.assertEqual(result.status_code, 422, result.get_json())
                    self.assertIn("otro dominio", result.get_json()["error"])
                    self.assertEqual(self.mandates.list_all(), [])

    def test_bridge_404_is_a_missing_task_not_authentication_outage(self):
        from app.services.security_exercise import NandutestBridge, NandutestTaskNotFound
        from unittest.mock import MagicMock
        mock_response = MagicMock(status_code=404)
        fake_client = MagicMock()
        fake_client.__enter__.return_value.request.return_value = mock_response
        with patch("app.services.security_exercise.httpx.Client", return_value=fake_client):
            with self.assertRaisesRegex(NandutestTaskNotFound, "123456"):
                NandutestBridge(secret="test-secret-value-longer-than-32-bytes").request(123456, "GET")

    def test_bridge_409_keeps_scope_error_not_transport_error(self):
        from app.services.security_exercise import NandutestBridge, AssessmentInvalid
        from unittest.mock import MagicMock
        mock_response = MagicMock(status_code=409)
        fake_client = MagicMock()
        fake_client.__enter__.return_value.request.return_value = mock_response
        with patch("app.services.security_exercise.httpx.Client", return_value=fake_client):
            with self.assertRaisesRegex(AssessmentInvalid, "piloto no está aprobado"):
                NandutestBridge(secret="test-secret-value-longer-than-32-bytes").request(123456, "GET")

    def test_no_active_check_without_nandutest_prior_approval(self):
        with self._stack(self.admin):
            self._grant()
        with self._stack(self.researcher):
            case_id = self._create().get_json()["data"]["id"]
            with patch.object(api, "NandutestBridge") as bridge:
                denial = self.client.post(f"/api/security-exercises/cases/{case_id}/check", json={})
                self.assertEqual(denial.status_code, 409)
                bridge.return_value.request.assert_not_called()

    def test_approved_researcher_runs_passive_check_without_extra_prompts(self):
        with self._stack(self.admin):
            grant = self._grant().get_json()["data"]
        with self._stack(self.researcher):
            case_id = self._create().get_json()["data"]["id"]
            with patch.object(api, "_read_bridge", return_value={
                "task_id": 1234, "approved": True, "approved_domain": "example.com",
                "mode": "passive_https", "checks": [],
            }):
                with patch.object(api, "NandutestBridge") as bridge:
                    bridge.return_value.request.return_value = {
                        "task_id": 1234, "outcome": "ok", "mode": "passive_https",
                    }
                    answer = self.client.post(f"/api/security-exercises/cases/{case_id}/check", json={})
                    self.assertEqual(answer.status_code, 200, answer.get_json())
                    bridge.return_value.request.assert_called_once_with(
                        1234, "POST", {"domain": "example.com"},
                    )
                    self.assertEqual(answer.get_json()["data"]["state"], "comprobacion_pasiva")
            report = self.client.get(f"/api/security-exercises/cases/{case_id}/report")
            self.assertEqual(report.status_code, 200)
            self.assertIn(b"no ejecutados", report.data)
        with self._stack(self.admin):
            revoked = self.client.post("/api/security-exercises/approvals/" + grant["id"] + "/revoke", json={})
            self.assertEqual(revoked.status_code, 200)
        with self._stack(self.researcher):
            with patch.object(api, "NandutestBridge") as bridge:
                blocked = self.client.post(f"/api/security-exercises/cases/{case_id}/check", json={})
                self.assertEqual(blocked.status_code, 403)
                bridge.assert_not_called()
                self.assertEqual(self._create().status_code, 403)
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{case_id}/report").status_code, 200)

    def test_readonly_grant_blocks_passive_checks(self):
        with self._stack(self.admin):
            self._grant(allow_passive=False)
        with self._stack(self.researcher):
            case = self._create().get_json()["data"]
            with patch.object(api, "NandutestBridge") as bridge:
                denied = self.client.post(f"/api/security-exercises/cases/{case['id']}/check", json={})
                self.assertEqual(denied.status_code, 403)
                bridge.assert_not_called()

    def test_shared_project_requires_exact_admin_mandate_not_general_project_access(self):
        shared_project = "proj_aaaaaaaaaaaa"
        with self._stack(self.admin):
            with patch.object(api, "can_access_project", return_value=True):
                approved = self.client.post("/api/security-exercises/approvals", json={
                    "researcher_id": "researcher-ci", "target": "example.com",
                    "task_id": 1234, "project_id": shared_project,
                    "expires_days": 30, "allow_passive": True,
                })
                self.assertEqual(approved.status_code, 201, approved.get_json())
        with self._stack(self.researcher):
            # No generic access to the other project: only this exact
            # project-target-task mandate unlocks the exercise.
            with patch.object(api, "can_access_project", return_value=False):
                permitted = self.client.post("/api/security-exercises/cases", json={
                    "target": "example.com", "task_id": 1234,
                    "project_id": shared_project,
                    "objective": "Auditar integración del proyecto autorizado",
                })
                self.assertEqual(permitted.status_code, 201, permitted.get_json())
                denied = self.client.post("/api/security-exercises/cases", json={
                    "target": "other.example.com", "task_id": 1234,
                    "project_id": shared_project,
                    "objective": "Intento fuera del dominio autorizado",
                })
                self.assertEqual(denied.status_code, 403)

    def test_optional_project_selector_and_actionable_validation(self):
        with self._stack(self.admin):
            payload = {
                "researcher_id": "researcher-ci",
                "target": "example.com",
                "task_id": 1234,
                "expires_days": 30,
                "allow_passive": True,
            }
            # Leaving the optional dropdown on "Sin proyecto" is valid.
            empty = self.client.post(
                "/api/security-exercises/approvals",
                json={**payload, "project_id": "   "},
            )
            self.assertEqual(empty.status_code, 201, empty.get_json())
            self.assertIsNone(empty.get_json()["data"]["project_id"])

            # A project name must never be silently accepted as scope.
            bad = self.client.post(
                "/api/security-exercises/approvals",
                json={**payload, "project_id": "Pentest Wally"},
            )
            self.assertEqual(bad.status_code, 422)
            self.assertIn("lista", bad.get_json()["error"])

            invalid_type = self.client.post(
                "/api/security-exercises/approvals",
                json={**payload, "project_id": ["proj_aaaaaaaaaaaa"]},
            )
            self.assertEqual(invalid_type.status_code, 422)

            with patch.object(api, "can_access_project", return_value=True):
                valid = self.client.post(
                    "/api/security-exercises/approvals",
                    json={**payload, "project_id": " proj_aaaaaaaaaaaa "},
                )
                self.assertEqual(valid.status_code, 201, valid.get_json())
                self.assertEqual(
                    valid.get_json()["data"]["project_id"], "proj_aaaaaaaaaaaa",
                )

    def test_administrator_provisions_automatically_without_task_id(self):
        with self._stack(self.admin):
            with patch.object(api, "NandutestBridge") as Bridge:
                Bridge.return_value.provision.return_value = {
                    "task_id": 7788, "approved_domain": "example.com",
                    "mode": "passive_https", "automatically_provisioned": True,
                }
                response = self.client.post("/api/security-exercises/approvals", json={
                    "researcher_id": "researcher-ci", "target": "example.com",
                    "expires_days": 7, "allow_passive": True,
                })
                self.assertEqual(response.status_code, 201, response.get_json())
                self.assertEqual(response.get_json()["data"]["task_id"], 7788)
                Bridge.return_value.provision.assert_called_once()
        with self._stack(self.researcher):
            response = self._create(task_id=7788)
            self.assertEqual(response.status_code, 201, response.get_json())

    def test_non_admin_cannot_provision_and_model_only_scope_stays_inactive(self):
        with self._stack(self.researcher):
            with patch.object(api, "NandutestBridge") as Bridge:
                response = self.client.post("/api/security-exercises/approvals", json={
                    "researcher_id": "researcher-ci", "target": "example.com",
                    "allow_passive": True,
                })
                self.assertEqual(response.status_code, 403)
                Bridge.assert_not_called()
        with self._stack(self.admin):
            with patch.object(api, "NandutestBridge") as Bridge:
                Bridge.return_value.provision.return_value = {
                    "task_id": 7788, "approved_domain": "example.com",
                    "mode": "passive_https", "automatically_provisioned": True,
                }
                response = self.client.post("/api/security-exercises/approvals", json={
                    "researcher_id": "researcher-ci", "target": "example.com",
                    "allow_passive": False, "expires_days": 7,
                })
                self.assertEqual(response.status_code, 201)
                self.assertFalse(Bridge.return_value.provision.call_args.kwargs["allow_passive"])

    def test_telemetry_metrics_are_scoped_and_not_fabricated(self):
        self.assertEqual(self.telemetry.summary("example.com")["passive_observations"], 0)
        with self._stack(self.admin):
            self._grant(allow_passive=False)
        with self._stack(self.researcher):
            case = self._create().get_json()["data"]
            self.telemetry.observe_ndt(case, {
                "checks": [{"checked_at":"2026-11-30T00:00:00Z",
                           "outcome":"ok","http_status":200,"latency_ms":30}],
            })
            self.telemetry.observe_ndt(case, {
                "checks": [{"checked_at":"2026-11-30T00:00:00Z",
                           "outcome":"ok","http_status":200,"latency_ms":30}],
            })
            result = self.client.get("/api/security-exercises/metrics?target=example.com")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.get_json()["data"]["passive_observations"], 1)
            self.assertFalse(result.get_json()["data"]["model_retrained"])
        with self._stack(self.other):
            self.assertEqual(self.client.get(
                "/api/security-exercises/metrics?target=example.com"
            ).status_code, 404)

    def test_cross_user_isolation(self):
        with self._stack(self.admin):
            self._grant()
        with self._stack(self.researcher):
            id_one = self._create().get_json()["data"]["id"]
        with self._stack(self.other):
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{id_one}").status_code, 404)
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{id_one}/report").status_code, 404)
        with self._stack(self.admin):
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{id_one}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
