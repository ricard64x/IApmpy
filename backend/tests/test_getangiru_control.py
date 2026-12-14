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
