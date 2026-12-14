import unittest
from unittest.mock import patch
from flask import Flask, g
from app.api import getangiru_control as ctl


class ControlTest(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.secret_key = "test-only"
        app.register_blueprint(ctl.control)
        self.actor = {"id": "A", "role": "administrator"}

        @app.before_request
        def bind_test_actor():
            # Match the request context populated by install_auth in production.
            g.tenondera_user = self.actor

        self.client = app.test_client()
        env = patch.dict(ctl.os.environ, {"GETANGIRU_GH_NANDUTEST": "mock",
                                          "GETANGIRU_GH_TENONDERA": "mock"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        mock = patch.object(ctl, "remote", return_value={"sha":"abc","commit":{"sha":"def"}})
        self.remote = mock.start()
        self.addCleanup(mock.stop)

    def send(self, target="nandutest", **body):
        return self.client.post("/api/getangiru/control", json=dict(body, target=target))

    def test_permissions(self):
        for actor in (None, {"id": "C", "role": "analyst"}, {"id": "D", "role": "researcher"}):
            with self.subTest(actor=actor), patch.object(self, "actor", actor):
                self.assertEqual(self.send(prompt="Estado").status_code, 403)
                self.assertEqual(self.send(prompt="Activar aviso").status_code, 403)
                self.assertEqual(self.send(confirm="invalid").status_code, 403)
        self.assertEqual(self.send("otro", prompt="Estado").status_code, 400)
        self.assertEqual(self.send(prompt="otro").status_code, 400)
        self.remote.assert_not_called()

    def test_ticket(self):
        ticket = self.send(prompt="Activar aviso").json["ticket"]
        self.assertEqual(self.send("tenondera", confirm=ticket).status_code, 409)
        with patch.object(self, "actor", {"id": "B", "role": "administrator"}):
            self.assertEqual(self.send(confirm=ticket).status_code, 409)
        with patch("time.time", return_value=4000000000):
            self.assertEqual(self.send(confirm=ticket).status_code, 409)
        self.assertEqual(self.remote.call_count, 1)
        self.assertEqual(self.send(confirm=ticket).status_code, 200)
        url, _, payload = self.remote.call_args.args
        self.assertTrue(url.endswith("/artex-global/contents/getangiru-maintenance.txt"))
        self.assertEqual(payload["sha"], "abc")

    def test_read(self):
        with patch.dict(ctl.os.environ, {"GETANGIRU_FLY_TENONDERA":"fake"}):
            self.remote.side_effect = [{"sha":"abc"}, [{"state":"started"}]]
            self.assertIn("1 started", self.send("tenondera", prompt="Estado").json["message"])

    def test_model_cannot_write(self):
        with patch.object(ctl, "interpret", return_value="off"):
            self.assertIn("ticket", self.send(prompt="desactivar").json)
        self.assertEqual(len(self.remote.call_args.args), 2)
        with patch.object(ctl, "interpret", return_value="invalid"):
            self.assertEqual(self.send(prompt="algo").status_code, 400)
        self.assertEqual(self.remote.call_count, 1)

    def test_private_intent(self):
        import hashlib
        import hmac
        from unittest.mock import Mock
        from contextlib import ExitStack
        def respond(url, headers, data, **options):
            self.assertEqual(url, "http://sprite-getangiru._peer.internal:18081/v1/control/intent")
            self.assertFalse(options["allow_redirects"])
            secret = hmac.digest(b"x"*32, b"getangiru/control/v1", "sha256")
            prefix = (headers["X-Time"]+"."+headers["X-Nonce"]+".").encode()
            self.assertEqual(headers["X-Signature"], hmac.new(secret, prefix+data, hashlib.sha256).hexdigest())
            proof = hmac.new(secret, b"reply."+prefix+b"status", hashlib.sha256).hexdigest()
            response = Mock(status_code=200)
            response.json.return_value = {"action":"status","proof":proof}
            return response
        with ExitStack() as stack:
            stack.enter_context(patch.dict(ctl.os.environ, {"GETANGIRU_PUSH_SECRET":"x"*32}))
            post = stack.enter_context(patch.object(ctl.requests.Session, "post", side_effect=respond))
            self.assertEqual(ctl.interpret("cómo está"), "status")
            post.side_effect = None
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"action":"on","proof":"invalid"}
            self.assertEqual(self.send(prompt="Estado").status_code, 409)
            self.remote.assert_not_called()


    def test_feature_inbox(self):
        from tempfile import TemporaryDirectory
        base = "/api/getangiru/features/"
        one, two = base+"nandutest", base+"tenondera"
        body = {"description": "Activar aviso"}
        with TemporaryDirectory() as tmp, patch.object(ctl.Config, "UPLOAD_FOLDER", tmp):
            for actor in (None, {"id":"B", "role":"analyst"}):
                with patch.object(self, "actor", actor):
                    for method in ("GET","POST","PATCH"):
                        self.assertEqual(self.client.open(one, method=method, json=body).status_code, 403)
            self.assertEqual(self.client.post(base+"other", json=body).status_code, 400)
            for value in (" ", "x"*3001, None, []):
                self.assertEqual(self.client.post(one, json={"description":value}).status_code, 400)
            created = self.client.post(one, json=body)
            self.assertEqual(created.status_code, 201)
            self.assertEqual(self.client.post(one, json=body).json["id"], created.json["id"])
            self.assertEqual(self.client.get(two).json["items"], [])
            self.assertEqual(self.client.post(two, json=body).status_code, 201)
            change = {"id":created.json["id"], "version":1, "state":"En revisión"}
            self.assertEqual(self.client.patch(two, json=change).status_code, 409)
            self.assertEqual(self.client.patch(one, json=change).status_code, 200)
            self.assertEqual(self.client.patch(one, json=change).status_code, 409)
            self.assertEqual(self.client.get(one).json["items"][0]["state"], "En revisión")
            for i in range(10):
                self.client.post(one, json={"description":str(i)})
            page = self.client.get(one).json
            self.assertTrue(page["more"])
            last = page["items"][-1]["id"]
            self.assertEqual(self.client.get(one+"?before="+str(last)).json["items"][0]["id"], created.json["id"])
        self.remote.assert_not_called()

    def test_chat_is_separate_from_commands(self):
        url = "/api/getangiru/chat"
        body = {"target":"tenondera", "prompt":"¿Y después?", "history":[
            {"role":"user","content":"hola"},{"role":"assistant","content":"Buenas"}]}
        with patch.object(ctl, "_answer", return_value="Activar aviso") as answer:
            with patch.object(self, "actor", None):
                self.assertEqual(self.client.post(url,json=body).status_code,403)
            for bad in ({"history":[{"role":"system","content":"x"}]*2},
                        {"target":"otro"}, {"prompt":" "}, {"history":body["history"]*5}):
                self.assertEqual(self.client.post(url,json={**body, **bad}).status_code,400)
            answer.assert_not_called()
            reply = self.client.post(url,json=body)
            self.assertEqual(reply.json, {"success":True, "message":"Activar aviso"})
            self.assertEqual(answer.call_args.args[0][1:3], body["history"])
            self.assertNotIn("mock", str(answer.call_args))
            answer.side_effect = RuntimeError("private-token")
            error = self.client.post(url,json=body)
            self.assertEqual(error.status_code,503)
            self.assertNotIn("private-token",error.get_data(as_text=True))
            self.remote.assert_not_called()

    def test_monitor_only_reads(self):
        with patch.object(ctl, "interpret") as intent:
            reply = self.send(prompt="Activar aviso", live=True)
            self.assertTrue(reply.json["partial"])
            self.assertNotIn("ticket",reply.json)
            intent.assert_not_called()
            self.assertEqual(len(self.remote.call_args.args),2)
