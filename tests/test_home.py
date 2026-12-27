import datetime
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fnos/app/server"))
import devices, services, scenes, providers, review


class Home(unittest.TestCase):
    def setUp(self):
        self.state = dict(
            root="demo", enabled=True, permission="read-only", model="deepseek-flash"
        )
        self.lock = threading.RLock()
        self.config = dict(
            op="add",
            kind="ha",
            room="客厅",
            name="台灯",
            entity="light.reading",
            secret="mock_token_test",
            write=True,
            allowed=["turn_on"],
            independent=True,
            url="https://example.invalid",
        )
        self.http = MagicMock()
        mock = patch.object(
            devices.http.client, "HTTPSConnection", return_value=self.http
        )
        mock.start()
        self.addCleanup(mock.stop)
        r = self.http.getresponse.return_value
        r.status = 200
        r.read.return_value = b'{"entity_id":"light.reading","state":"on"}'
        self.add()
        self.job = dict(
            tools={"other": True, "shell": True},
            review="auto",
            _ownerControl=True,
            limit="read-only",
        )
        self.step = dict(name="台灯", action="turn_on", params={})

    def add(self, **kwargs):
        return services.manage(
            self.state,
            self.state.update,
            {**self.config, **kwargs},
            self.lock,
            lambda: False,
        )

    def manage(self, **kwargs):
        return scenes.manage(
            self.state, self.state.update, dict(name="阅读", **kwargs), self.lock
        )

    def chat(self, action="call", tool="turn_on"):
        return services.operate(
            self.state,
            self.job,
            dict(
                action=action, name="阅读" if action == "scene" else "台灯", tool=tool
            ),
            lambda: True,
            lambda n, p, r: review.decision(
                self.job, n, p, lambda: True, service_read=r, device_write=not r
            ),
        )

    def test_gate(self):
        self.assertFalse(review.allowed(self.job, "bash"))
        with self.assertRaises(services.Problem):
            self.chat(tool="turn_off")
        self.job["_ownerControl"] = False
        with self.assertRaises(services.Problem):
            self.chat()
        self.job["_ownerControl"] = True
        self.job["review"] = "readonly"
        with self.assertRaises(services.Problem):
            self.chat()
        self.job["review"] = "auto"
        with patch.object(services.journal, "mark"):
            self.chat()
        self.assertEqual(self.http.request.call_count, 2)

    def test_controls(self):
        identity = self.state["services"]["台灯"]["id"]
        with self.assertRaises(ValueError):
            self.manage(op="device", action="turn_on", confirm=identity)
        d = {**self.step, "confirm": identity, "op": "device"}
        r = scenes.manage(self.state, self.state.update, d, self.lock)
        self.assertIn("on", r["results"][0])
        self.state["enabled"] = False
        with self.assertRaises(ValueError):
            scenes.manage(self.state, self.state.update, d, self.lock)

    def test_scene(self):
        self.manage(op="put", steps=[self.step])
        with patch.object(services.journal, "mark"):
            self.chat("scene")
            with self.assertRaises(services.Problem):
                self.chat("scene")
        self.assertEqual(self.http.request.call_count, 3)

    def test_changed(self):
        self.manage(op="put", steps=[self.step])
        self.add(replace=True)
        with self.assertRaises(services.Problem):
            self.chat("scene")
        self.state["root"] = "other"
        self.assertFalse(self.manage()["items"])

    def test_order(self):
        self.add(name="卧室灯")
        steps = [self.step, dict(self.step, name="卧室灯")]
        self.manage(op="put", steps=steps)
        self.add(name="卧室灯", replace=True, write=False)
        with patch.object(devices.Device, "call") as fn:
            with self.assertRaises(services.Problem):
                self.chat("scene")
            fn.assert_not_called()

    def test_schedule(self):
        stamp = datetime.datetime(2026, 1, 1, 19, 30)
        with self.assertRaises(ValueError):
            self.manage(op="put", clock="19:30", steps=[self.step])
        self.manage(op="put", clock="19:30", schedule=True, steps=[self.step])
        for _ in range(3):
            scenes.tick(self.state, self.state.update, self.lock, stamp)
        self.assertEqual(self.http.request.call_count, 3)
        self.assertEqual(self.manage()["items"][0]["last"], "2026-01-01")

    def test_stop(self):
        row = self.manage(op="put", steps=[self.step, self.step])["items"][0]
        with patch.object(devices.Device, "call", side_effect=TimeoutError()) as fn:
            with self.assertRaises(ValueError):
                self.manage(op="run", rev=row["rev"], confirm=row["rev"])
            self.assertEqual(fn.call_count, 1)


class Models(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(
            providers.endpoint("http://127.0.0.1:11434"), "http://127.0.0.1:11434/v1"
        )
        self.assertEqual(
            providers.endpoint("https://api.example.com/v1/chat/completions"),
            "https://api.example.com/v1",
        )
        for url in [
            "http://example.com",
            "http://169.254.169.254",
            "https://foo@bar",
            "http://10.0.0.1",
            "https://example.com?key=secret",
        ]:
            with self.assertRaises(ValueError):
                providers.endpoint(url)

    def test_separation(self):
        state = {"key": "original"}
        data = providers.manage(
            state,
            state.update,
            dict(
                op="put",
                name="本地",
                model="llm",
                key="private",
                url="http://127.0.0.1:11434",
            ),
            lambda: False,
        )
        self.assertNotIn("private", str(data))
        self.assertEqual(state["key"], "original")
        p = state["providers"]["自选/本地"]
        j = dict(q="hi", root="x", model="自选/本地", _service=MagicMock())
        with patch.object(
            providers,
            "request",
            return_value=dict(choices=[dict(message={"content": "OK"})]),
        ) as request:
            self.assertEqual(
                providers.chat(
                    p,
                    j,
                    lambda: True,
                    [dict(root="x", model="自选/本地", providerId="old")],
                ),
                "OK",
            )
            payload = request.call_args.args[2]
            self.assertNotIn("tools", payload)
            self.assertEqual(len(payload["messages"]), 2)

    def test_tools(self):
        tool = MagicMock(return_value={"ok": True})
        job = dict(q="测试", root="x", model="alt", _service=tool)
        call = dict(
            id="x", function=dict(name="service", arguments='{"action":"environment"}')
        )
        with patch.object(
            providers,
            "request",
            side_effect=[
                dict(choices=[dict(message=dict(tool_calls=[call]))]),
                dict(choices=[dict(message=dict(content="ok"))]),
            ],
        ):
            self.assertEqual(
                providers.chat(
                    dict(model="x", key="", tools=True), job, lambda: True, []
                ),
                "ok",
            )
            tool.assert_called_once_with({"action": "environment"})
