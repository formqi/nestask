"""Workspace-bound device adapters. Only fixed actions on configured targets."""

import http.client
import ipaddress
import json
import re
import socket
from urllib.parse import urlsplit

PRIVATE = tuple(
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
ACTIONS = {
    "light": ("turn_on", "turn_off"),
    "switch": ("turn_on", "turn_off"),
    "fan": ("turn_on", "turn_off"),
    "media_player": ("turn_on", "turn_off", "media_play", "media_pause", "volume_set"),
    "sensor": (),
    "binary_sensor": (),
}
LABELS = dict(
    state="查询当前状态",
    turn_on="打开",
    turn_off="关闭",
    media_play="播放",
    media_pause="暂停",
    volume_set="调整音量，百分比 0 到 100",
    wake="发送网络唤醒包，不能确认是否开机",
    capability="查看网络唤醒配置，无法读取电源状态",
)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def configure(d):
    kind = d.get("kind")
    room = str(d.get("room", "")).strip()
    check(re.fullmatch(r"[\w .-]{1,32}", room), "请填写房间名称")
    if kind == "wol":
        mac = str(d.get("mac", "")).strip().replace("-", ":").lower()
        check(
            re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", mac)
            and mac != "00:00:00:00:00:00"
            and not int(mac[:2], 16) & 1,
            "请填写有效的单播 MAC 地址",
        )
        return dict(room=room, kind=kind, mac=mac, url="", secret="", auth="none")
    check(kind == "ha", "请选择设备类型")
    entity = str(d.get("entity", "")).strip()
    check(
        re.fullmatch(r"[a-z_]+\.[a-z0-9_]{1,128}", entity)
        and entity.split(".")[0] in ACTIONS,
        "支持灯、开关、风扇、播放器和传感器的实体 ID",
    )
    url = str(d.get("url", "")).strip().rstrip("/")
    try:
        u = urlsplit(url)
        valid = (
            u.hostname
            and u.port != 0
            and u.username is None
            and not (u.query or u.fragment or u.path)
        )
        if u.scheme == "http":
            ip = ipaddress.IPv4Address(u.hostname)
            valid = (
                valid and d.get("plain") is True and any(ip in net for net in PRIVATE)
            )
        else:
            valid = valid and u.scheme == "https"
    except (ValueError, TypeError):
        valid = False
    check(
        valid and len(url) < 512 and not re.search(r"[\s\\]", url),
        "请填写 HTTPS 根地址，明文仅可显式选择私有 IPv4",
    )
    secret = str(d.get("secret", "")).strip()
    check(
        re.fullmatch("[A-Za-z0-9_.~-]{10,4096}", secret), "请在专用输入框填写访问令牌"
    )
    return dict(
        room=room, kind=kind, entity=entity, url=url, secret=secret, auth="bearer"
    )


class Device:
    def __init__(self, item):
        self.item = item

    def catalog(self):
        item = self.item
        if item["kind"] == "ha":
            actions = ("state",) + ACTIONS[item["entity"].split(".")[0]]
        else:
            actions = ("capability", "wake")
        result = {}
        for key in actions:
            read = key in ("state", "capability")
            if not read and (
                not item["write"] or key not in item.get("allowed", actions)
            ):
                continue
            schema = dict(type="object", properties={}, additionalProperties=False)
            if key == "volume_set":
                schema.update(
                    properties=dict(
                        percent=dict(type="integer", minimum=0, maximum=100)
                    ),
                    required=["percent"],
                )
            result[key] = dict(
                name=key,
                description=item["room"] + " · " + LABELS[key],
                inputSchema=schema,
                annotations=dict(readOnlyHint=read),
            )
        return result

    def probe(self):
        if self.item["kind"] == "ha":
            return self.call("state", {})
        return {"status": "地址格式有效，未发送唤醒包"}

    def send(self, method, params):
        check(method == "tools/call", "操作不支持")
        return dict(structuredContent=self.call(params["name"], params["arguments"]))

    def call(self, key, args):
        check(key in self.catalog(), "设备未授权该操作")
        if key == "volume_set":
            check(
                set(args) == {"percent"}
                and type(args["percent"]) is int
                and 0 <= args["percent"] <= 100,
                "音量须为 0 到 100 的整数",
            )
        else:
            check(args == {}, "该操作不接受额外参数")
        if key == "capability":
            return {"status": "已配置网络唤醒，不代表设备在线"}
        if key == "wake":
            mac = bytes.fromhex(self.item["mac"].replace(":", ""))
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(b"\xff" * 6 + mac * 16, ("255.255.255.255", 9))
            return {"status": "唤醒包已发出，开机状态未知"}
        u = urlsplit(self.item["url"])
        entity = self.item["entity"]
        cls = (
            http.client.HTTPSConnection
            if u.scheme == "https"
            else http.client.HTTPConnection
        )
        c = cls(u.hostname, u.port, timeout=6)
        headers = {
            "Authorization": "Bearer " + self.item["secret"],
            "Content-Type": "application/json",
        }
        try:
            if key == "state":
                c.request("GET", "/api/states/" + entity, headers=headers)
            else:
                payload = {"entity_id": entity}
                if key == "volume_set":
                    payload["volume_level"] = args["percent"] / 100
                c.request(
                    "POST",
                    "/api/services/" + entity.split(".")[0] + "/" + key,
                    json.dumps(payload),
                    headers,
                )
            res = c.getresponse()
            check(res.status == 200, "设备授权或请求失败，请检查地址、实体和权限")
            if key != "state":
                return {"status": "已提交，需再次查询状态"}
            raw = res.read(262145)
            check(len(raw) <= 262144, "设备响应过大")
            data = json.loads(raw)
            check(
                isinstance(data, dict)
                and data.get("entity_id") == entity
                and isinstance(data.get("state"), str),
                "返回实体不匹配",
            )
            attrs = data.get("attributes") or {}
            result = {"state": data["state"][:80]}
            if isinstance(attrs, dict) and isinstance(
                attrs.get("volume_level"), (int, float)
            ):
                result["volume_percent"] = round(attrs["volume_level"] * 100)
            return result
        finally:
            c.close()


def actions(item):
    c = Device(dict(item, write=True))
    c.item.pop("allowed", None)
    return [k for k, v in c.catalog().items() if not v["annotations"]["readOnlyHint"]]


def grant(item, d):
    choices = actions(item)
    requested = d.get("allowed", choices) if item["write"] else []
    check(
        isinstance(requested, list) and all(k in choices for k in requested),
        "请核对允许的设备动作",
    )
    check(not item["write"] or requested, "请至少选择一个控制动作")
    item.update(
        allowed=list(dict.fromkeys(requested)),
        independent=d.get("independent") is True and item["write"],
    )
    return item
