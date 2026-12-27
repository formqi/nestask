import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fnos/app/server"))
import services
import devices


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.s = dict(root="demo")
        self.conf = dict(
            kind="ha",
            room="起居室",
            name="音响",
            url="https://ha.invalid",
            entity="media_player.test",
            secret="mock_token_test",
            write=False,
            op="add",
        )
        self.job = dict(
            tools={"other": True}, limit="danger-full-access", review="auto"
        )
        self.conn = MagicMock()
        p = patch.object(devices.http.client, "HTTPSConnection", return_value=self.conn)
        p.start()
        self.addCleanup(p.stop)
        self.reply = self.conn.getresponse.return_value
        self.reply.status = 200
        self.reply.read.return_value = json.dumps(
            dict(
                entity_id="media_player.test",
                state="idle",
                attributes={"volume_level": 0.4, "location": "private"},
            )
        ).encode()

    def manage(self, **extra):
        return services.manage(
            self.s,
            self.s.update,
            {**self.conf, **extra},
            threading.RLock(),
            lambda: False,
        )

    def call(self, tool, params=None):
        return services.operate(
            self.s,
            self.job,
            dict(action="call", name="音响", tool=tool, arguments=params or {}),
            lambda: True,
            lambda *_: True,
        )

    def test_summary(self):
        self.assertNotIn("mock_token_test", str(self.manage()))
        self.assertEqual(
            json.loads(self.call("state")), dict(state="idle", volume_percent=40)
        )
        self.assertNotIn("private", self.call("state"))
        self.assertEqual(services.rows({**self.s, "root": "another"}), {})

    def test_read_only(self):
        self.manage()
        with self.assertRaises(services.Problem):
            self.call("turn_on")
        self.assertEqual(self.conn.request.call_count, 1)

    def test_context(self):
        self.manage(write=True)
        self.job["review"] = "readonly"
        with self.assertRaises(services.Problem):
            self.call("turn_on")

    def test_volume(self):
        self.manage(write=True)
        with patch.object(services.journal, "mark"):
            self.call("volume_set", {"percent": 21})
            with self.assertRaises(services.Problem):
                self.call("volume_set", {"percent": 21})
        args = self.conn.request.call_args.args
        self.assertEqual(args[:2], ("POST", "/api/services/media_player/volume_set"))
        self.assertEqual(
            json.loads(args[2]),
            {"entity_id": "media_player.test", "volume_level": 0.21},
        )

    def test_denied_params(self):
        self.manage(write=True)
        client = devices.Device(services.rows(self.s)["音响"])
        for params in [
            {"percent": -1},
            {"percent": True},
            {"percent": 101},
            {"percent": 2, "entity_id": "other"},
        ]:
            with self.assertRaises(ValueError):
                client.call("volume_set", params)
        self.assertEqual(self.conn.request.call_count, 1)

    def test_bad_targets(self):
        for url in [
            "http://example.invalid",
            "http://127.0.0.1",
            "https://name:secret@ha.invalid",
            "https://ha.invalid/other",
        ]:
            with self.assertRaises(ValueError):
                self.manage(url=url, plain=True)
        with self.assertRaises(ValueError):
            self.manage(entity="lock.test")
        with self.assertRaises(ValueError):
            self.manage(url="http://192.168.0.2")
        self.assertFalse(self.conn.request.called)

    def test_no_redirect(self):
        self.reply.status = 302
        with self.assertRaises(services.Problem):
            self.manage()
        self.assertFalse(services.rows(self.s))

    def test_wake_only(self):
        with patch.object(devices.socket, "socket") as udp:
            self.manage(kind="wol", mac="02:01:02:03:04:05", write=True)
            self.assertFalse(udp.called)
            with patch.object(services.journal, "mark"):
                self.call("wake")
                self.call("capability")
                self.assertFalse(self.job["_checked"])
            frame, target = (
                udp.return_value.__enter__.return_value.sendto.call_args.args
            )
            self.assertEqual(target, ("255.255.255.255", 9))
            self.assertEqual(frame, b"\xff" * 6 + bytes.fromhex("020102030405") * 16)
        self.assertNotIn("mock_token_test", str(self.s))
