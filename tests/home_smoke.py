"""Standalone HTTP integration check. Local model and simulated device settings only."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile, threading, json, time, os, socket, subprocess, sys
import urllib.request as http


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        assert self.path == "/v1/models"
        self.send({"data": [{"id": "demo"}]})

    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert msg["model"] == "demo" and msg["tools"]
        if msg["messages"][-1]["role"] == "tool":
            assert "room" in msg["messages"][-1]["content"]
            response = dict(content="devices-ok")
        else:
            response = dict(
                tool_calls=[
                    dict(
                        type="function",
                        id="demo",
                        function=dict(
                            name="service", arguments='{"action":"environment"}'
                        ),
                    )
                ]
            )
        self.send({"choices": [{"message": response}]})


def run(root):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    client = http.build_opener(http.ProxyHandler({}))
    url = f"http://127.0.0.1:{port}/"

    def api(path, **data):
        req = http.Request(
            url + path,
            json.dumps(data).encode(),
            {"Content-Type": "application/json", "Authorization": sid},
        )
        return json.load(client.open(req, timeout=8))

    runner = Path(__file__).resolve().parents[1] / "linux/run.py"
    env = dict(
        os.environ,
        NEST_HOST="127.0.0.1",
        NEST_PORT=str(port),
        NEST_DATA=str(root / "data"),
        NEST_ROOT=str(root / "work"),
        HOME=str(root),
    )
    for cycle in range(2):
        proc = subprocess.Popen([sys.executable, "-B", str(runner)], cwd=root, env=env)
        try:
            for i in range(80):
                if proc.poll() is not None:
                    raise RuntimeError("app exited")
                try:
                    html = client.open(url, timeout=2).read().decode()
                    break
                except OSError:
                    time.sleep(0.12)
            assert 'id="sceneList"' in html and 'id="altKey"' in html
            sid = ""
            sid = api("login", code=(root / "data/login-code.txt").read_text().strip())[
                "sid"
            ]
            assert api("runtime-info")["python"]
            if not cycle:
                endpoint = "http://127.0.0.1:" + str(model.server_port)
                assert api("providers", op="probe", url=endpoint)["models"] == ["demo"]
                api(
                    "providers",
                    op="put",
                    url=endpoint,
                    name="test",
                    model="demo",
                    tools=True,
                )
                api(
                    "services",
                    op="add",
                    kind="wol",
                    room="room",
                    name="pc",
                    mac="02:01:02:03:04:05",
                    write=True,
                    allowed=["wake"],
                )
                assert api("services", op="test", name="pc")["count"] == 2
                api(
                    "scenes",
                    op="put",
                    name="night",
                    steps=[dict(name="pc", action="wake")],
                )
                api("model", model="自选/test")
                api("start", thread="chat-test", model="自选/test", q="hello")
                for i in range(70):
                    rows = api("history", source="chat-test")["log"]
                    if rows:
                        break
                    time.sleep(0.12)
                assert rows and rows[0]["result"] == "devices-ok", rows
            else:
                state = api("state")
                assert state["ready"] and state["model"] == "自选/test"
                item = api("scenes")["items"][0]
                api("scenes", op="delete", name=item["name"], rev=item["rev"])
                api("services", op="remove", name="pc")
                api("model", model="deepseek-flash")
                api("providers", op="remove", name="test")
                assert not api("providers")["items"] and not api("services")["services"]
        finally:
            proc.terminate()
            proc.wait(timeout=8)
    print(
        "HTTP login, model discovery, tool roundtrip, configuration, restart and removal OK"
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Model) as model,
    ):
        threading.Thread(target=model.serve_forever, daemon=True).start()
        try:
            run(Path(tmp))
        finally:
            model.shutdown()
