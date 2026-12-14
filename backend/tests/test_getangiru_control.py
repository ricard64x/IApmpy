import unittest
from unittest.mock import patch
from flask import Flask
from app.api import getangiru_control as ctl


class ControlTest(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.secret_key = "test-only"
        app.register_blueprint(ctl.control)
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
        with patch.object(ctl, "is_admin", return_value=False):
            self.assertEqual(self.send(prompt="Estado").status_code, 403)
        self.assertEqual(self.send("otro", prompt="Estado").status_code, 400)
        self.assertEqual(self.send(prompt="otro").status_code, 400)
        self.remote.assert_not_called()

    def test_ticket(self):
        ticket = self.send(prompt="Activar aviso").json["ticket"]
        self.assertEqual(self.send("tenondera", confirm=ticket).status_code, 409)
        with patch.object(ctl, "current_user", return_value={"id":"B"}):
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
