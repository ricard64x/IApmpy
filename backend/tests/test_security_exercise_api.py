"""Flask exercise orchestration tests. All Ñandutest calls are simulated."""
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from app.api import security_exercise as api
from app.services.security_exercise import SecurityExerciseStore


class SecurityExerciseApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=SecurityExerciseStore(self.temp.name)
        app=Flask(__name__)
        app.config["TESTING"]=True
        app.register_blueprint(api.security_exercise_bp,url_prefix="/api/security-exercises")
        self.client=app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def _auth(self):
        return (
            patch.object(api,"is_admin",return_value=True),
            patch.object(api,"current_user",return_value={"id":"admin-ci"}),
            patch.object(api,"_store",return_value=self.store),
            patch.object(api,"getangiru_context",return_value={"engine":"stride_reglas","getangiru_status":"sin_contexto"}),
        )

    def _create(self,task_id=1234):
        return self.client.post("/api/security-exercises/cases",json={
            "target":"example.com","objective":"Auditar vectores de seguridad autorizados",
            "task_id":task_id,"approval_ticket":"CHG-2026-ABC",
            "confirmed_scope":True
        })

    def test_admin_only(self):
        with patch.object(api,"is_admin",return_value=False):
            self.assertEqual(self.client.get("/api/security-exercises/capabilities").status_code,403)
            self.assertEqual(self._create().status_code,403)

    def test_prompt_never_runs_a_network_check(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for ctx in self._auth(): stack.enter_context(ctx)
            with patch.object(api,"NandutestBridge") as ndt:
                res=self._create()
                self.assertEqual(res.status_code,201,res.get_json())
                self.assertEqual(res.get_json()["data"]["state"],"modelado")
                ndt.assert_not_called()

    def test_explicit_scope_and_task_authorization(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for ctx in self._auth(): stack.enter_context(ctx)
            missing=self.client.post("/api/security-exercises/cases",json={
                "target":"example.com","objective":"Modelar las amenazas de mi aplicación"
            })
            self.assertEqual(missing.status_code,422)
            created=self._create().get_json()["data"]
            case_id=created["id"]
            with patch.object(api,"NandutestBridge") as bridge:
                bridge.return_value.request.return_value={
                    "task_id":1234,"approved":False,"approved_domain":"example.com","mode":"passive_https"
                }
                denied=self.client.post(f"/api/security-exercises/cases/{case_id}/check",json={"confirm_passive_check":True})
                self.assertEqual(denied.status_code,409)
                bridge.return_value.request.assert_called_once_with(1234,"GET")
            with patch.object(api,"NandutestBridge") as bridge:
                bridge.return_value.request.side_effect=[
                    {"task_id":1234,"approved":True,"approved_domain":"example.com","mode":"passive_https"},
                    {"task_id":1234,"outcome":"ok","mode":"passive_https"},
                    {"task_id":1234,"approved":True,"approved_domain":"example.com","mode":"passive_https","checks":[]}
                ]
                accepted=self.client.post(f"/api/security-exercises/cases/{case_id}/check",json={"confirm_passive_check":True})
                self.assertEqual(accepted.status_code,200,accepted.get_json())
                self.assertEqual(accepted.get_json()["data"]["state"],"comprobacion_pasiva")
                self.assertEqual(bridge.return_value.request.call_count,3)
            report=self.client.get(f"/api/security-exercises/cases/{case_id}/report")
            self.assertEqual(report.status_code,200)
            self.assertIn(b"Tenonder",report.data)
            self.assertIn(b"no ejecutados",report.data)

    def test_no_auto_check_without_confirmation(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            for ctx in self._auth():stack.enter_context(ctx)
            case=self._create().get_json()["data"]
            with patch.object(api,"NandutestBridge") as ndt:
                r=self.client.post("/api/security-exercises/cases/"+case["id"]+"/check",json={})
                self.assertEqual(r.status_code,422)
                ndt.assert_not_called()


if __name__=="__main__":
    unittest.main()
