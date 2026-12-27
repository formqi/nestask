"""Explicit action lists, scoped to an authorized workspace and device revision."""

import re
import secrets
import threading

import devices

running = threading.Lock()


def require(v, msg):
    if not v:
        raise ValueError(msg)


def available(s):
    return {k: v for k, v in s.get("scenes", {}).items() if v["root"] == s["root"]}


def validate(s, steps, stored=False):
    require(isinstance(steps, list) and 1 <= len(steps) <= 12, "请选择 1 至 12 个动作")
    result = []
    for x in steps:
        name = x["name"]
        item = s.get("services", {}).get(name)
        require(
            item and item.get("kind") in ("ha", "wol") and item["root"] == s["root"],
            "设备不存在或工作区不匹配",
        )
        require(
            not stored or x.get("id") == item["id"], "设备配置已变更，请重新保存场景"
        )
        action = x["action"]
        require(
            item["write"]
            and action in item.get("allowed", [])
            and action in devices.Device(item).catalog(),
            "设备未开放该动作",
        )
        params = x.get("params", {})
        if action == "volume_set":
            require(
                isinstance(params, dict)
                and set(params) == {"percent"}
                and type(params["percent"]) is int
                and 0 <= params["percent"] <= 100,
                "请填写 0 到 100 的整数音量",
            )
        else:
            require(params == {}, "此动作不需要参数")
        result.append(dict(name=name, action=action, params=params, id=item["id"]))
    return result


def public(steps):
    return [{k: x[k] for k in ("name", "action", "params")} for x in steps]


def execute(s, steps, guard):
    require(running.acquire(False), "另一个场景正在运行，请稍后核对状态")
    try:
        rows = validate(s, steps, True)
        completed = []
        for i, x in enumerate(rows):
            require(
                guard() and s.get("enabled") and s.get("tools", {}).get("other", True),
                "设备操作已暂停",
            )
            item = s["services"].get(x["name"])
            require(
                item and item["id"] == x["id"] and item["root"] == s["root"],
                "设备已更新，已停止执行",
            )
            try:
                dev = devices.Device(item)
                dev.call(x["action"], x["params"])
                result = "已发出唤醒包，开机状态未知"
                if item["kind"] == "ha":
                    state = dev.call("state", {})
                    result = "已提交，当前 " + state["state"]
                    if "volume_percent" in state:
                        result += " · 音量 " + str(state["volume_percent"]) + "%"
                completed.append(x["name"] + " · " + result)
            except Exception:
                raise ValueError(
                    "已提交 "
                    + str(i)
                    + " 项，第 "
                    + str(i + 1)
                    + " 项结果不确定。已停止，请先核对设备状态"
                ) from None
        return completed
    finally:
        running.release()


def manage(s, save, d, lock):
    op = d.get("op", "list")
    name = d.get("name", "").strip()
    with lock:
        root = s["root"]
        rows = dict(s.get("scenes", {}))
        row = available(s).get(name)
        if op == "put":
            require(re.fullmatch(r"[\w .-]{1,40}", name), "请填写场景名")
            require(
                name not in rows or row and row["rev"] == d.get("rev"),
                "名称已使用或场景已变更",
            )
            require(row or len(rows) < 50, "最多保存 50 个场景")
            clock = d.get("clock", "")
            require(
                not clock or re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock),
                "时间格式错误",
            )
            require(not clock or d.get("schedule") is True, "请明确确认定时执行")
            steps = validate(s, d["steps"])
            rows[name] = dict(
                root=root,
                rev=secrets.token_hex(12),
                steps=steps,
                clock=clock,
                last=(row or {}).get("last", ""),
                enabled=True,
                status="",
            )
            save(scenes=rows)
        elif op in ("delete", "toggle", "run"):
            require(row and row["rev"] == d.get("rev"), "场景已变更，请刷新")
            if op == "delete":
                rows.pop(name)
            elif op == "toggle":
                rows[name] = dict(
                    row, enabled=not row["enabled"], rev=secrets.token_hex(12)
                )
            else:
                require(
                    row["enabled"] and d.get("confirm") == row["rev"], "请确认当前场景"
                )
                steps = row["steps"]
            if op != "run":
                save(scenes=rows)
        elif op == "device":
            steps = validate(s, [d])
            require(d.get("confirm") == steps[0]["id"], "设备已变更，请刷新")
        else:
            require(op == "list", "无法识别的操作")
        if op not in ("run", "device"):
            return dict(
                items=[
                    dict(name=k, **dict(v, steps=public(v["steps"])))
                    for k, v in available(s).items()
                ]
            )
    return dict(
        results=execute(
            s,
            steps,
            lambda: (
                s["root"] == root and (op == "device" or available(s).get(name) == row)
            ),
        )
    )


def tick(s, save, lock, now):
    if not s.get("enabled") or not s.get("tools", {}).get("other", True):
        return
    today = now.date().isoformat()
    with lock:
        due = [
            (k, v)
            for k, v in available(s).items()
            if v["enabled"]
            and v.get("clock") == now.strftime("%H:%M")
            and v.get("last", "") < today
        ]
    for name, row in due:
        with lock:
            if available(s).get(name) != row:
                continue
            active = dict(row, last=today, status="已启动，等待核对")
            save(scenes={**s["scenes"], name: active})
        try:
            outcome = "；".join(
                execute(s, active["steps"], lambda: available(s).get(name) == active)
            )
        except ValueError as e:
            outcome = str(e)
        with lock:
            if s["scenes"].get(name) == active:
                save(scenes={**s["scenes"], name: dict(active, status=outcome)})
