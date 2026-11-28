# -*- coding: utf-8 -*-
"""AutoDL 容器实例 Pro API 的最小客户端（纯标准库，无第三方依赖）。

官方文档：https://www.autodl.com/docs/instance_pro_api/
Token 获取：AutoDL 控制台 -> 账号 -> 设置 -> 开发者 Token
鉴权方式：请求头 Authorization: <token>

只暴露本管线需要的读/写能力：状态、详情、开机、关机、实例列表。
"""
from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any

API_BASE = "https://api.autodl.com"


class AutoDLError(RuntimeError):
    """API 返回非 Success 或网络层失败时抛出。"""

    def __init__(self, code: str, msg: str, path: str = "") -> None:
        self.code = code
        self.msg = msg
        self.path = path
        super().__init__(f"{code}: {msg} ({path})")


class AutoDL:
    def __init__(self, token: str, base: str = API_BASE, timeout: int = 20) -> None:
        self.token = (token or "").strip()
        self.base = (base or API_BASE).rstrip("/")
        self.timeout = timeout

    # ------------------------------------------------------------------ 低层
    def _call(self, method: str, path: str, body: dict | None = None) -> dict[str, Any]:
        if not self.token:
            raise AutoDLError("NoToken", "缺少 AutoDL Token，请写入 autodl.token 或设置 AUTODL_TOKEN")
        url = self.base + path
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", self.token)
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json")
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise AutoDLError(f"HTTP{e.code}", detail, path) from None
        except urllib.error.URLError as e:
            raise AutoDLError("NetErr", str(getattr(e, "reason", e)), path) from None
        except TimeoutError:
            raise AutoDLError("Timeout", "请求超时", path) from None
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            raise AutoDLError("BadJSON", raw[:300], path) from None
        if payload.get("code") != "Success":
            raise AutoDLError(str(payload.get("code")), str(payload.get("msg", "")), path)
        return payload

    # ------------------------------------------------------------------ 高层
    def status(self, instance_uuid: str) -> str:
        """running / stopped / shutdown / ..."""
        js = self._call("GET", "/api/v1/dev/instance/pro/status", {"instance_uuid": instance_uuid})
        return str(js.get("data") or "unknown")

    def snapshot(self, instance_uuid: str) -> dict[str, Any]:
        js = self._call("GET", "/api/v1/dev/instance/pro/snapshot", {"instance_uuid": instance_uuid})
        return js.get("data") or {}

    def power_on(self, instance_uuid: str, start_command: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"instance_uuid": instance_uuid, "payload": "gpu"}
        if start_command:
            body["start_command"] = start_command
        return self._call("POST", "/api/v1/dev/instance/pro/power_on", body)

    def power_off(self, instance_uuid: str) -> dict[str, Any]:
        return self._call("POST", "/api/v1/dev/instance/pro/power_off", {"instance_uuid": instance_uuid})

    def list_instances(self, page_index: int = 1, page_size: int = 20) -> dict[str, Any]:
        js = self._call("POST", "/api/v1/dev/instance/pro/list",
                        {"page_index": page_index, "page_size": page_size})
        return js.get("data") or {}

    def find(self, instance_uuid: str) -> dict[str, Any] | None:
        for item in (self.list_instances(1, 50).get("list") or []):
            if item.get("uuid") == instance_uuid:
                return item
        return None


class DryRunAutoDL:
    """--dry-run 时用的假客户端，把状态写到本机 state 文件，不产生任何费用。"""

    def __init__(self, store: dict) -> None:
        self.store = store

    def status(self, instance_uuid: str) -> str:
        return self.store.get("fake_status", "stopped")

    def snapshot(self, instance_uuid: str) -> dict[str, Any]:
        return {"ssh_command": "ssh -p 0 root@dry-run", "payg_price": 278}

    def power_on(self, instance_uuid: str, start_command: str | None = None) -> dict[str, Any]:
        self.store["fake_status"] = "running"
        self.store["fake_started_at"] = self.store.get("fake_started_at") or "now"
        return {"code": "Success", "_dry": True}

    def power_off(self, instance_uuid: str) -> dict[str, Any]:
        self.store["fake_status"] = "stopped"
        self.store["fake_started_at"] = None
        return {"code": "Success", "_dry": True}

    def list_instances(self, page_index: int = 1, page_size: int = 20) -> dict[str, Any]:
        return {"list": []}

    def find(self, instance_uuid: str) -> dict[str, Any] | None:
        return None
