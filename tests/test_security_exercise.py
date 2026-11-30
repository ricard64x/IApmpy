"""Threat modeling, integrity, owner isolation, and report correctness — no network."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
# The GitHub host runs lightweight tests without backend dependencies.
# Use a no-network stub only when httpx is absent; the production image
# exercises the actual installed library in Flask integration tests.
try:
    import httpx  # noqa: F401
except ModuleNotFoundError:
    import types
    stub = types.ModuleType("httpx")
    stub.Client = None
    stub.TimeoutException = type("TimeoutException", (Exception,), {})
    stub.TransportError = type("TransportError", (Exception,), {})
    sys.modules["httpx"] = stub

FILE=Path(__file__).resolve().parents[1]/"backend/app/services/security_exercise.py"
spec=importlib.util.spec_from_file_location("ndt_exercise",FILE)
s=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=s
spec.loader.exec_module(s)


class SecurityExerciseUnitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=s.SecurityExerciseStore(self.temp.name)
    def tearDown(self):
        self.temp.cleanup()

    def test_exact_domain_only(self):
        self.assertEqual(s.valid_domain("Authorized-Target.com"),"authorized-target.com")
        for invalid in ("https://example.com","example.com/api","localhost","127.0.0.1","example.local","bad_domain.test","", "user@example.com"):
            with self.subTest(invalid=invalid),self.assertRaises(s.AssessmentInvalid):
                s.valid_domain(invalid)

    def test_threat_model_is_analytical_not_real(self):
        m=s.threat_model("example.com","Revisar aplicación y continuidad",context={"getangiru_status":"sin_contexto"})
        self.assertEqual(len(m["vectors"]),5)
        self.assertEqual(m["concurrent_analyses"],2)
        self.assertEqual(m["concurrent_network_tests"],0)
        self.assertFalse(any(v["real_origin"] for v in m["vectors"]))
        self.assertTrue(all(v["state"]=="no_ejecutado" for v in m["vectors"]))

    def test_owner_isolation_and_report_no_fabrication(self):
        m=s.threat_model("example.com","Revisar seguridad del sistema",{"getangiru_status":"sin_contexto"})
        record=self.store.create(owner_id="admin-one",project_id=None,target="example.com",objective="Revisar seguridad del sistema",task_id=120,ticket="CHG-2026-ABC",threat=m)
        self.assertIsNone(self.store.read(record["id"],"other-admin"))
        report=s.markdown_report(record)
        self.assertIn("sin ejecución técnica de este vector",report)
        self.assertIn("Orígenes de red simultáneos: no implementados",report)
        self.assertIn("no ejecutada",report)
        self.assertNotIn("CHG-2026-ABC",report)
        self.assertIn("example.com",report)
        self.assertEqual(len(self.store.list("admin-one")),1)
        new=self.store.update(record["id"],"admin-one",state="comprobacion_pasiva",ndt_status={
            "approved":True,"approved_domain":"example.com","authorization_status":"vigente",
            "checks":[{"outcome":"ok"}],"confirmed_findings_count":0
        },check_result={"outcome":"ok","mode":"passive_https"})
        self.assertEqual(new["ndt_status"]["checks"][0]["outcome"],"ok")
        self.assertIn("no ejecutados",s.markdown_report(new))

    def test_bridge_pinned_url_and_secret(self):
        with self.assertRaises(s.BridgeUnavailable):
            s.NandutestBridge(secret="short")
        with self.assertRaises(s.BridgeUnavailable):
            s.NandutestBridge(secret="x"*48,base="https://attacker.example/")
        with self.assertRaises(s.BridgeUnavailable):
            s.NandutestBridge(secret="x"*48,base="http://artex-global-py.fly.dev")
        self.assertEqual(s.NandutestBridge(secret="x"*48).base,"https://artex-global-py.fly.dev")

    def test_automatic_signed_provisioning_has_no_real_network(self):
        bridge=s.NandutestBridge(secret="z"*48)
        seen=[]
        class Response:
            status_code=201
            def json(self):
                return {"task_id":144, "approved_domain":"procesa.com.py",
                        "mode":"passive_https","automatically_provisioned":True}
        class Client:
            def __init__(self,**kwargs): pass
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def request(self,method,url,content,headers):
                seen.append((method,url,json.loads(content),headers))
                return Response()
        with patch.object(s.httpx,"Client",Client):
            result=bridge.provision(
                domain="procesa.com.py", administrator_id="admin-ci",
                researcher_id="researcher-ci", allow_passive=True,
                expires_days=7, interval_minutes=60,
            )
        self.assertEqual(result["task_id"],144)
        self.assertEqual(len(seen),1)
        method,url,body,headers=seen[0]
        self.assertEqual(method,"POST")
        self.assertEqual(url,"https://artex-global-py.fly.dev/api/integrations/tenondera/v1/provision")
        self.assertEqual(body["domain"],"procesa.com.py")
        self.assertTrue(body["allow_passive"])
        self.assertEqual(body["interval_minutes"],60)
        self.assertEqual(body["expires_days"],7)
        self.assertEqual(len(body["request_id"]),32)
        self.assertEqual(len(headers["X-Tenondera-Signature"]),64)
        self.assertNotIn("admin-ci",json.dumps(body))
        self.assertNotIn("researcher-ci",json.dumps(body))

    def test_signed_bridge_has_no_credentials_in_body(self):
        bridge=s.NandutestBridge(secret="z"*48)
        class DummyResponse:
            status_code=200
            def json(self):
                return {"task_id":3,"approved_domain":"example.com","approved":False,"mode":"passive_https"}
        class DummyClient:
            def __init__(self,**kwargs):
                self.kwargs=kwargs
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def request(self,method,url,content,headers):
                self_outer.called=(method,url,content,headers)
                return DummyResponse()
        self_outer=self
        with patch.object(s.httpx,"Client",DummyClient):
            result=bridge.request(3,"GET")
        self.assertFalse(result["approved"])
        method,url,content,h=self.called
        self.assertEqual(method,"GET")
        self.assertEqual(urlsplit(url).hostname,"artex-global-py.fly.dev")
        self.assertEqual(content,b"")
        self.assertNotIn("z"*48,repr(h))
        self.assertEqual(len(h["X-Tenondera-Signature"]),64)


if __name__=="__main__":
    unittest.main()
