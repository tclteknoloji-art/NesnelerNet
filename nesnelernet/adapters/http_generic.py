"""Evrensel HTTP / REST IoT sürücüsü (Modem, Shelly, Tasmota, WLED, ESP32)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.adapters.wol import ping_device
from nesnelernet.core.models import CommandResult, Device


def _extract_title(html: str) -> str | None:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return re.sub(r"\s+", " ", match.group(1)).strip()[:120]


class HttpGenericAdapter(DeviceAdapter):
    name = "http_generic"
    description = "HTTP/REST tabanlı akıllı cihazlar (Shelly, Tasmota, WLED, ESP32, Modem)"
    supported_commands = [
        "ping",
        "http_info",
        "power_toggle",
        "power_on",
        "power_off",
        "custom_http",
    ]

    async def execute(
        self,
        device: Device,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        params = params or {}

        if command == "ping":
            ok, latency_ms = await ping_device(device.ip)
            return CommandResult(
                success=ok,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=(
                    f"{device.ip} yanıt verdi ({latency_ms} ms)"
                    if ok
                    else f"{device.ip} yanıt vermedi"
                ),
                data={"reachable": ok, "latency_ms": latency_ms},
            )

        scheme = device.adapter_config.get("scheme") or (
            "https" if (443 in device.open_ports and 80 not in device.open_ports) else "http"
        )
        port = device.adapter_config.get("port") or (443 if scheme == "https" else 80)
        base_url = f"{scheme}://{device.ip}" if port in (80, 443) else f"{scheme}://{device.ip}:{port}"

        if command == "http_info":
            path = str(params.get("path", "/"))
            url = f"{base_url}{path}"
            try:
                async with httpx.AsyncClient(verify=False, timeout=3.0, follow_redirects=True) as client:
                    resp = await client.get(url)
                title = _extract_title(resp.text) if "html" in resp.headers.get("content-type", "").lower() else None
                return CommandResult(
                    success=True,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"HTTP {resp.status_code} ({title or resp.headers.get('server', 'Yanıt alındı')})",
                    data={
                        "url": str(resp.url),
                        "status_code": resp.status_code,
                        "server": resp.headers.get("server"),
                        "content_type": resp.headers.get("content-type"),
                        "title": title,
                    },
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"HTTP bağlantı hatası ({url}): {exc}",
                )

        if command in ("power_toggle", "power_on", "power_off"):
            # Cihaza özel endpoint tanımlıysa onu kullan; yoksa Shelly / Tasmota / ESP32 varsayılanını dene
            action = {
                "power_toggle": "toggle",
                "power_on": "on",
                "power_off": "off",
            }[command]
            custom_path = device.adapter_config.get(f"{command}_path")
            vendor_lower = (device.vendor or "").lower()

            if custom_path:
                path = custom_path
            elif "shelly" in vendor_lower:
                path = f"/relay/0?turn={action}"
            elif "tasmota" in (device.hostname or "").lower():
                tasmota_cmd = {"toggle": "Toggle", "on": "On", "off": "Off"}[action]
                path = f"/cm?cmnd=Power%20{tasmota_cmd}"
            else:
                path = f"/api/power/{action}"

            url = f"{base_url}{path}"
            try:
                async with httpx.AsyncClient(verify=False, timeout=3.0) as client:
                    resp = await client.get(url)
                ok = 200 <= resp.status_code < 300
                return CommandResult(
                    success=ok,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Güç komutu ({action}) gönderildi -> HTTP {resp.status_code}",
                    data={"url": url, "status_code": resp.status_code, "body": resp.text[:300]},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Cihaza erişilemedi ({url}): {exc}",
                    data={"url": url, "hint": "Cihaz ayarlarından özel HTTP endpoint tanımlayabilirsiniz."},
                )

        if command == "custom_http":
            method = str(params.get("method", "GET")).upper()
            path = str(params.get("path", "/"))
            if not path.startswith("/"):
                path = f"/{path}"
            url = f"{base_url}{path}"
            payload = params.get("json")
            try:
                async with httpx.AsyncClient(verify=False, timeout=4.0) as client:
                    resp = await client.request(method, url, json=payload)
                return CommandResult(
                    success=200 <= resp.status_code < 400,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"{method} {url} -> HTTP {resp.status_code}",
                    data={"status_code": resp.status_code, "body": resp.text[:500]},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"İstek hatası ({url}): {exc}",
                )

        return CommandResult(
            success=False,
            device_id=device.id,
            adapter=self.name,
            command=command,
            message=f"Desteklenmeyen komut: {command}",
        )
