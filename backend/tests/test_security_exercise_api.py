"""Role-scoped security exercise API tests: no network or real pentesting."""
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from flask import Flask

from app.api import security_exercise as api
from app.services.security_exercise import SecurityExerciseStore
from app.services.security_approvals import SecurityApprovalStore


def demo_user(user_id, role):
    return {"id": user_id, "role": role, "active": 1, "must_change_password": 0}


class AdminMandateAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = SecurityExerciseStore(self.tmp.name)
        self.approvals = SecurityApprovalStore(self.tmp.name)
        app = Flask(__name__)
        app.config["TESTING"] = True
        app.register_blueprint(api.security_exercise_bp, url_prefix="/api/security-exercises")
        self.client = app.test_client()
        self.users = {
            "admin-ci": demo_user("admin-ci", "administrator"),
            "res-1": demo_user("res-1", "researcher"),
            "res-2": demo_user("res-2", "researcher"),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def session(self, user_id):
        ctx = ExitStack()
        user = self.users[user_id]
        ctx.enter_context(patch.object(api, "is_admin", return_value=user["role"] == "administrator"))
        ctx.enter_context(patch.object(api, "current_user", return_value=user))
        ctx.enter_context(patch.object(api, "get_user", side_effect=lambda x: self.users.get(x)))
        ctx.enter_context(patch.object(api, "_store", return_value=self.store))
        ctx.enter_context(patch.object(api, "_approval_store", return_value=self.approvals))
        ctx.enter_context(patch.object(api, "getangiru_context", return_value={
            "engine": "stride_reglas", "getangiru_status": "sin_contexto",
        }))
        return ctx

    def grant(self, assignee="res-1", vectors=None, task=1234, domain="example.com"):
        with self.session("admin-ci"):
            response = self.client.post("/api/security-exercises/approvals", json={
                "user_id": assignee, "target": domain, "task_id": task,
                "vectors": vectors or ["auth", "api", "perimeter", "data", "resilience"],
            })
            self.assertEqual(response.status_code, 201, response.get_json())
            return response.get_json()["data"]

    def create(self, approval_id):
        return self.client.post("/api/security-exercises/cases", json={
            "approval_id": approval_id,
            "objective": "Ejercitar seguridad autorizada y producir un informe con evidencias",
        })

    def test_admin_controls_grants_and_investigator_cannot_grant(self):
        with self.session("res-1"):
            denied = self.client.post("/api/security-exercises/approvals", json={
                "user_id": "res-1", "target": "example.com", "task_id": 1234,
            })
            self.assertEqual(denied.status_code, 403)
        approval = self.grant()
        with self.session("res-1"):
            listed = self.client.get("/api/security-exercises/approvals")
            self.assertEqual(len(listed.get_json()["data"]), 1)
            forbidden = self.client.post(f"/api/security-exercises/approvals/{approval['id']}/revoke", json={})
            self.assertEqual(forbidden.status_code, 403)
        with self.session("res-2"):
            self.assertEqual(self.client.get("/api/security-exercises/approvals").get_json()["data"], [])

    def test_grant_scope_is_immutable_and_modeling_never_runs_network(self):
        approval = self.grant(vectors=["auth", "perimeter"])
        with self.session("res-1"), patch.object(api, "NandutestBridge") as remote:
            no_grant = self.client.post("/api/security-exercises/cases", json={
                "target": "example.com", "objective": "Prueba de seguridad del servicio",
            })
            self.assertEqual(no_grant.status_code, 422)
            injected = self.client.post("/api/security-exercises/cases", json={
                "approval_id": approval["id"], "target": "otro-dominio.com",
                "objective": "Prueba del otro dominio",
            })
            self.assertEqual(injected.status_code, 422)
            result = self.create(approval["id"])
            self.assertEqual(result.status_code, 201, result.get_json())
            case = result.get_json()["data"]
            self.assertEqual(case["target"], "example.com")
            self.assertEqual(case["task_id"], 1234)
            self.assertEqual({v["id"] for v in case["threat_model"]["vectors"]}, {"auth", "perimeter"})
            remote.assert_not_called()
        with self.session("res-2"):
            denied = self.client.get(f"/api/security-exercises/cases/{case['id']}")
            self.assertEqual(denied.status_code, 404)
            self.assertEqual(self.create(approval["id"]).status_code, 403)

    def test_no_arbitrary_count_quota_and_history_is_paginated(self):
        approval = self.grant(task=None)
        with self.session("res-1"), patch.object(api, "NandutestBridge") as remote:
            for i in range(43):
                result = self.create(approval["id"])
                self.assertEqual(result.status_code, 201, f"exercise #{i}")
            self.assertEqual(len(self.client.get("/api/security-exercises/cases").get_json()["data"]), 43)
            self.assertEqual(len(self.client.get("/api/security-exercises/cases?offset=40").get_json()["data"]), 3)
            remote.assert_not_called()

    def test_no_repeated_confirmation_after_admin_grant_and_revoke_blocks_tests(self):
        approval = self.grant()
        with self.session("res-1"):
            case = self.create(approval["id"]).get_json()["data"]
            # One-click checking has no second client-side approval field.
            with patch.object(api, "NandutestBridge") as bridge:
                bridge.return_value.request.side_effect = [
                    {"task_id": 1234, "approved": True, "approved_domain": "example.com", "mode": "passive_https"},
                    {"task_id": 1234, "mode": "passive_https", "outcome": "ok"},
                    {"task_id": 1234, "approved": True, "approved_domain": "example.com", "mode": "passive_https", "checks": []},
                ]
                allowed = self.client.post(f"/api/security-exercises/cases/{case['id']}/check", json={})
                self.assertEqual(allowed.status_code, 200, allowed.get_json())
                self.assertEqual(bridge.return_value.request.call_count, 3)
            with patch.object(api, "NandutestBridge") as bridge:
                forbidden = self.client.post(f"/api/security-exercises/cases/{case['id']}/check", json={
                    "target": "other.example.com",
                })
                self.assertEqual(forbidden.status_code, 422)
                bridge.assert_not_called()
        with self.session("admin-ci"):
            revoked = self.client.post(f"/api/security-exercises/approvals/{approval['id']}/revoke", json={})
            self.assertEqual(revoked.status_code, 200)
            self.assertFalse(revoked.get_json()["data"]["active"])
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{case['id']}/report").status_code, 200)
        with self.session("res-1"), patch.object(api, "NandutestBridge") as bridge:
            self.assertEqual(self.create(approval["id"]).status_code, 403)
            self.assertEqual(self.client.post(f"/api/security-exercises/cases/{case['id']}/check", json={}).status_code, 409)
            bridge.assert_not_called()

    def test_technical_check_rejected_without_nandutest_scope(self):
        approval = self.grant(vectors=["auth", "api"])
        with self.session("res-1"), patch.object(api, "NandutestBridge") as bridge:
            case = self.create(approval["id"]).get_json()["data"]
            response = self.client.post(f"/api/security-exercises/cases/{case['id']}/check", json={})
            self.assertEqual(response.status_code, 409)
            bridge.assert_not_called()

    def test_admin_can_view_all_investigator_reports(self):
        approval = self.grant()
        with self.session("res-1"):
            case = self.create(approval["id"]).get_json()["data"]
        with self.session("admin-ci"):
            result = self.client.get("/api/security-exercises/cases")
            self.assertIn(case["id"], [row["id"] for row in result.get_json()["data"]])
            self.assertEqual(self.client.get(f"/api/security-exercises/cases/{case['id']}/report").status_code, 200)


if __name__ == "__main__":
    unittest.main()
