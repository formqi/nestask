"""Optional OpenAI chat completions transport, also used by Ollama's /v1 API."""

import http.client
import ipaddress
import json
import os
import platform
import re
import secrets
import shutil
from urllib.parse import urlsplit

import services

PREFIX = "自选/"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def endpoint(raw, plain=False):
    url = raw.strip().rstrip("/")
    u = urlsplit(url)
    check(
        u.hostname
        and u.port != 0
        and not (u.username is not None or u.query or u.fragment)
        and not re.search(r"[\s\\\x00-\x1f]", url)
        and ".." not in u.path,
        "请填写模型接口根地址",
    )
    if u.scheme != "https":
        try:
            ip = ipaddress.ip_address(u.hostname)
            local = ip.is_loopback or (
                plain
                and any(
                    ip in ipaddress.ip_network(net)
                    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
                )
            )
        except ValueError:
            local = False
        check(
            u.scheme == "http" and local, "请用 HTTPS，或明确允许可信局域网的 HTTP 地址"
        )
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    return url if urlsplit(url).path else url + "/v1"


def request(profile, path, payload=None):
    u = urlsplit(profile["url"])
    cls = (
        http.client.HTTPSConnection
        if u.scheme == "https"
        else http.client.HTTPConnection
    )
    c = cls(u.hostname, u.port, timeout=120 if payload else 10)
    headers = {"Content-Type": "application/json"}
    if profile["key"]:
        headers["Authorization"] = "Bearer " + profile["key"]
    try:
        c.request(
            "POST" if payload else "GET",
            u.path + path,
            json.dumps(payload, ensure_ascii=False).encode() if payload else None,
            headers,
        )
        r = c.getresponse()
        check(
            r.status == 200,
            {
                401: "模型密钥无效",
                403: "模型访问被拒绝",
                404: "模型或接口路径不存在",
                429: "模型请求过于频繁或额度不足",
            }.get(r.status, "模型接口 HTTP " + str(r.status)),
        )
        b = r.read(4000001)
        check(len(b) <= 4000000, "模型返回内容过大")
        result = json.loads(b)
        check(
            isinstance(result, dict) and not result.get("error"), "模型返回格式不正确"
        )
        return result
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("无法连接模型，请检查服务地址、证书及网络") from None
    finally:
        c.close()


def profile(d):
    key = d.get("key", "").strip()
    check(re.fullmatch("[!-~]{0,4096}", key), "模型密钥格式错误")
    return dict(
        url=endpoint(d.get("url", ""), d.get("plain") is True),
        key=key,
        model=d.get("model", "").strip(),
        tools=d.get("tools") is True,
    )


def manage(s, save, d, busy):
    op = d.get("op", "list")
    entries = dict(s.get("providers", {}))
    if op == "probe":
        r = request(profile(d), "/models")
        ids = [
            x["id"]
            for x in r.get("data", [])
            if isinstance(x, dict) and isinstance(x.get("id"), str)
        ]
        check(ids, "服务未返回模型列表，可手动填写模型 ID")
        return dict(models=ids[:300])
    if op in ("put", "remove"):
        check(not busy(), "请等待任务结束后再改模型配置")
        name = d["name"].strip()
        check(re.fullmatch(r"[\w .-]{1,42}", name), "请填写简短的模型别名")
        ident = PREFIX + name
        if op == "remove":
            check(
                ident not in (s.get("model"), s.get("wxmodel")),
                "请先切换网页和微信当前使用的模型",
            )
            entries.pop(ident, None)
        else:
            check(
                ident not in entries and len(entries) < 24,
                "请换一个别名，最多配置 24 个模型",
            )
            p = profile(d)
            check(
                p["model"] and len(p["model"]) <= 160 and p["model"].isprintable(),
                "请输入模型 ID",
            )
            entries[ident] = dict(p, id=secrets.token_hex(12))
        save(providers=entries)
    return dict(
        items=[
            dict(
                name=k[len(PREFIX) :], url=p["url"], model=p["model"], tools=p["tools"]
            )
            for k, p in entries.items()
        ]
    )


def diagnostics(root, sdk):
    free = shutil.disk_usage(".").free // 1048576
    issues = []
    if not sdk:
        issues.append("未安装 DeepSeek SDK，可使用兼容接口或安装 Harness 依赖")
    if platform.system() == "Darwin" and int(platform.mac_ver()[0].split(".")[0]) < 14:
        issues.append(
            "当前 Harness 需要 macOS 14 以上。可改用兼容接口、Ollama 或 Linux 容器"
        )
    libc, version = platform.libc_ver()
    if (
        platform.system() == "Linux"
        and libc == "glibc"
        and version
        and tuple(map(int, version.split(".")[:2])) < (2, 28)
    ):
        issues.append("Harness 需要 glibc 2.28 以上，建议使用 Debian 12 容器")
    if not os.access(root, os.R_OK | os.X_OK):
        issues.append("工作目录不可读，请检查目录映射")
    if not os.access(".", os.W_OK):
        issues.append("数据目录无法写入")
    if free < 512:
        issues.append("可用空间不足 512 MiB")
    return dict(
        system=platform.system() + " " + platform.machine(),
        python=platform.python_version(),
        freeMiB=free,
        issues=issues,
    )


def chat(p, j, guard, history):
    tool = j.get("_service") if p["tools"] else None
    spec = services.SPEC
    msgs = [
        dict(
            role="system",
            content="你是栖信家庭助手。没有工具结果不能声称操作成功。"
            + (services.GUIDE if tool else "仅提供文字回答，未授权设备工具。"),
        )
    ]
    for row in reversed(history):
        if (
            row.get("model") != j["model"]
            or row.get("providerId") != p["id"]
            or row.get("root") != j["root"]
            or row.get("failed")
        ):
            continue
        msgs.extend(
            [
                dict(role="user", content=row["q"][:3000]),
                dict(role="assistant", content=row["result"][:4000]),
            ]
        )
    msgs.append(
        dict(
            role="user",
            content=j["q"] + ("\n附件资料\n" + j["_doc"] if j.get("_doc") else ""),
        )
    )
    for turn in range(12):
        check(guard(), "任务已取消")
        body = dict(model=p["model"], messages=msgs, stream=False)
        if tool:
            body["tools"] = [
                dict(
                    type="function",
                    function=dict(
                        name="service",
                        description=spec["description"],
                        parameters=spec["input_schema"],
                    ),
                )
            ]
        j["steps"] = ["正在请求 " + j["model"] + " · 第 " + str(turn + 1) + " 步"]
        r = request(p, "/chat/completions", body)
        check(guard(), "任务已取消")
        usage = r.get("usage") or {}
        for field, key in [
            ("input_tokens", "prompt_tokens"),
            ("output_tokens", "completion_tokens"),
        ]:
            if type(usage.get(key)) is int:
                totals = j.setdefault("usage", {})
                totals[field] = totals.get(field, 0) + usage[key]
        check(
            r.get("choices") and isinstance(r["choices"][0].get("message"), dict),
            "没有收到模型回复",
        )
        msg = r["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            text = msg.get("content")
            check(
                isinstance(text, str) and text.strip(),
                "模型未返回文本，请检查模型 ID 或工具支持",
            )
            return text.replace(p["key"], "***") if p["key"] else text
        check(
            tool and len(calls) == 1 and calls[0]["function"]["name"] == "service",
            "仅支持单步调用已授权服务",
        )
        call = calls[0]
        args = call["function"]["arguments"]
        if isinstance(args, str):
            args = json.loads(args)
        check(isinstance(args, dict), "模型工具参数无效")
        try:
            output = tool(args)
        except services.Problem as e:
            if j.get("blocked") or j.get("_uncertain"):
                raise
            output = str(e)[:240]
        msgs.append(
            dict(role="assistant", content=msg.get("content") or "", tool_calls=calls)
        )
        msgs.append(
            dict(
                role="tool",
                tool_call_id=call["id"],
                content=services.clean(json.dumps(output, ensure_ascii=False))[:16000],
            )
        )
    raise ValueError("已达到工具调用次数上限")
